"""The per-episode MCP server: granted tools only, hidden check never exposed, evaluator record."""

import asyncio
import json
import sys

from mcp import Client, StdioServerParameters

from enterprise_sandbox.env import GRANTS, Env
from enterprise_sandbox.mcp_server import create_server


def test_in_process_server_exposes_only_granted_tools_and_records(tmp_path):
    env = Env("soap_intake", seed=2, difficulty=1, workdir=tmp_path / "w")
    (tmp_path / "w").mkdir()
    record = tmp_path / "record.json"
    server = create_server(env, record, policy="test")

    async def run():
        async with Client(server) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert names == GRANTS["soap_intake"] | {"submit"}
            assert not any("hidden" in n or "check" in n for n in names)
            refused = await client.call_tool("submit", {})
            assert "approval" in json.dumps(refused.structured_content)
            await client.call_tool("request_approval", {"summary": "nothing done"})
            done = await client.call_tool("submit", {})
            return done.structured_content

    out = asyncio.run(run())
    assert out["done"] is True and out["training_reward"] == 0.0
    assert "hidden" not in json.dumps(out)
    rec = json.loads(record.read_text())
    assert rec["hidden_passed"] is False and rec["submitted"] is True and rec["policy"] == "test"


def test_stdio_server_writes_the_record_when_the_client_leaves(tmp_path):
    record = tmp_path / "rec.json"
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "enterprise_sandbox.mcp_server",
            "--task",
            "rest_sync",
            "--seed",
            "1",
            "--record",
            str(record),
        ],
    )

    async def run():
        async with Client(params) as client:
            res = await client.call_tool("rest_get", {"path": "/events/count"})
            return res.structured_content

    out = asyncio.run(run())
    assert out["done"] is False and "training_reward" not in out
    rec = json.loads(record.read_text())
    assert rec["done"] is False and rec["hidden_passed"] is False and rec["tool_calls"] == 1
