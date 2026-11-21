"""The MCP host: tools listed from a server, calls routed from the synchronous loop."""

import importlib.util
import json
import os
from dataclasses import dataclass

import pytest
from mcp.server import MCPServer

from agent_harness import mcp_host
from agent_harness.loop import HarnessConfig, run_episode
from agent_harness.prompts import load


@dataclass
class Reply:
    text: str
    input_tokens: int = 10
    output_tokens: int = 5
    seconds: float = 0.0
    key: str = ""
    cached: bool = False


def scripted(actions):
    it = iter(actions)
    return lambda messages: Reply(json.dumps({"thought": "", **next(it)}))


def small_server() -> MCPServer:
    server = MCPServer("test-shop", instructions="Count to three, then submit.")
    state = {"n": 0}

    @server.tool(description="increment(by): add to the counter")
    def increment(by: int) -> dict:
        state["n"] += by
        return {"result": {"n": state["n"]}, "done": False}

    @server.tool(description="submit(): finish")
    def submit() -> dict:
        return {"result": {"submitted": state["n"] == 3}, "done": True}

    @server.tool(description="explode(): always fails")
    def explode() -> dict:
        raise ValueError("boom")

    return server


def test_episode_over_an_in_process_mcp_server():
    def episode(tools, call_tool, instructions):
        names = sorted(t.name for t in tools)
        assert names == ["explode", "increment", "submit"]
        assert tools[[t.name for t in tools].index("increment")].input_schema["required"] == ["by"]
        chat = scripted(
            [
                {"tool": "increment", "args": {"by": "two"}},  # rejected by the schema check
                {"tool": "explode", "args": {}},
                {"tool": "increment", "args": {"by": 3}},
                {"tool": "submit", "args": {}},
            ]
        )
        cfg = HarnessConfig("v1", load("react-v1"), validate_args=True)
        return instructions, run_episode(instructions, tools, call_tool, chat, cfg)

    instructions, traj = mcp_host.run_with_server(small_server(), episode)
    assert instructions == "Count to three, then submit."
    assert [t.outcome for t in traj.turns] == ["invalid_args", "tool_error", "ok", "ok"]
    assert traj.stop_reason == "done" and traj.final["result"]["submitted"] is True


# The umbrella workspace has the enterprise-sandbox package; a split copy does not.
SANDBOX = importlib.util.find_spec("enterprise_sandbox") is not None


@pytest.mark.skipif(not SANDBOX, reason="enterprise-sandbox MCP server not installed here")
def test_sandbox_episode_record_stays_outside_the_mcp_channel(tmp_path, monkeypatch):
    """Against the real sandbox-mcp (umbrella only): the agent sees no hidden-check field."""
    from agent_harness.evalrun import sandbox_command

    record = tmp_path / "record.json"
    cmd = sandbox_command()
    params = mcp_host.stdio(
        cmd[0],
        [*cmd[1:], "--task", "soap_intake", "--seed", "4", "--record", str(record)],
        env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "UV_CACHE_DIR")},
    )

    def episode(tools, call_tool, instructions):
        chat = scripted(
            [
                {"tool": "request_approval", "args": {"summary": "nothing"}},
                {"tool": "submit", "args": {}},
            ]
        )
        return run_episode(
            instructions, tools, call_tool, chat, HarnessConfig("v0", load("react-v1"))
        )

    traj = mcp_host.run_with_server(params, episode)
    seen = json.dumps([t.result_preview for t in traj.turns]) + json.dumps(traj.final)
    assert traj.stop_reason == "done" and "hidden" not in seen
    rec = json.loads(record.read_text())
    assert rec["hidden_passed"] is False and rec["policy"] == "mcp-client"
