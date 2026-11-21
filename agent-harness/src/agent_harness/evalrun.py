"""Hidden-check pass^k on enterprise-sandbox tasks, per harness variant.

Each trial starts a fresh ``sandbox-mcp`` server for one seeded episode, runs the agent
through the MCP host, and reads the episode record that the server writes outside the
MCP channel (training reward and hidden check). The agent never sees that record.
Trials differ by sampling seed at a fixed temperature, so pass^k measures how reliably
a variant solves the same task. Every model call goes through the loopkit cache, so a
finished trial replays offline.
"""

from __future__ import annotations

import gzip
import json
import os
import shlex
import tempfile
import time
from pathlib import Path
from typing import Any

from agent_harness import mcp_host
from agent_harness.loop import ACTION_SCHEMA, Budget, HarnessConfig, Trajectory, run_episode
from agent_harness.prompts import load
from agent_harness.tools import ToolSpec
from loopkit.client import ModelClient
from loopkit.trace import Tracer, genai_attributes

MODELS = {
    "qwen3-4b": "ollama/qwen3:4b@sha256:"
    "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7#Q4_K_M",
    "qwen3-8b": "ollama/qwen3:8b@sha256:"
    "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41#Q4_K_M",
    "llama3.1-8b": "ollama/llama3.1:8b@sha256:"
    "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e#Q4_K_M",
    "qwen2.5-14b": "ollama/qwen2.5:14b-instruct@sha256:"
    "7cdf5a0187d5c58cc5d369b255592f7841d1c4696d45a8c8a9489440385b22f6#Q4_K_M",
}

TEMPERATURE = 0.6
MAX_TOKENS = 400

VARIANTS: dict[str, HarnessConfig] = {
    # The baseline: raw JSON results cut at a fixed length, no argument checks, no guard.
    "v0": HarnessConfig(name="v0", prompt=load("react-v1")),
    # Harness change H: shaped results, schema checks before calls, a repeat guard, a
    # progress note that survives history trimming, and spotlighted tool output.
    "v1": HarnessConfig(
        name="v1",
        prompt=load("react-v1"),
        result_chars=6000,
        shape_results=True,
        validate_args=True,
        loop_guard=2,
        history_chars=16000,
        progress_notes=True,
        spotlight=True,
    ),
}


def sandbox_command() -> list[str]:
    """The command that starts ``sandbox-mcp``; set AH_SANDBOX_MCP to override."""
    default = "uv run --frozen --package v2e-enterprise-sandbox sandbox-mcp"
    return shlex.split(os.environ.get("AH_SANDBOX_MCP", default))


def trial_name(task: str, seed: int, difficulty: int, trial: int) -> str:
    return f"{task}-s{seed}-d{difficulty}-t{trial}"


def run_trial(
    *,
    task: str,
    seed: int,
    difficulty: int,
    trial: int,
    config: HarnessConfig,
    model: str,
    cache_dir: Path,
    trace_dir: Path,
    budget: Budget,
) -> dict[str, Any]:
    snapshot = MODELS[model]
    client = ModelClient(snapshot, cache_dir)
    name = trial_name(task, seed, difficulty, trial)
    trace_dir.mkdir(parents=True, exist_ok=True)
    spans_tmp = trace_dir / f"{name}.otel.jsonl"
    spans_tmp.unlink(missing_ok=True)
    tracer = Tracer(spans_tmp, service_name="agent-harness")

    def chat(messages: list[dict[str, str]]) -> Any:
        return client.chat(
            messages,
            temperature=TEMPERATURE,
            seed=trial,
            max_tokens=MAX_TOKENS,
            json_schema=ACTION_SCHEMA,
            think=False if "qwen3" in snapshot else None,
            purpose=f"agent {config.name}",
        )

    with tempfile.TemporaryDirectory() as tmp:
        record_path = Path(tmp) / "record.json"
        cmd = sandbox_command()
        params = mcp_host.stdio(
            cmd[0],
            [
                *cmd[1:],
                "--task",
                task,
                "--seed",
                str(seed),
                "--difficulty",
                str(difficulty),
                "--record",
                str(record_path),
                "--policy",
                f"agent-harness-{config.name}",
            ],
            env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "UV_CACHE_DIR")},
        )

        def episode(
            tools: list[ToolSpec], call_tool: mcp_host.CallTool, instructions: str
        ) -> Trajectory:
            attrs = genai_attributes(
                operation="invoke_agent",
                provider="ollama",
                request_model=snapshot,
                agent_name=f"agent-harness-{config.name}",
                conversation_id=name,
            )
            with tracer.span(f"invoke_agent agent-harness-{config.name}", attrs):
                return run_episode(
                    instructions,
                    tools,
                    call_tool,
                    chat,
                    config,
                    budget,
                    tracer=tracer,
                    model_id=snapshot,
                )

        t0 = time.monotonic()
        traj = mcp_host.run_with_server(params, episode)
        wall = round(time.monotonic() - t0, 3)
        record = json.loads(record_path.read_text()) if record_path.exists() else {}

    traj_path = trace_dir / f"{name}.trajectory.json.gz"
    with gzip.open(traj_path, "wt", encoding="utf-8") as fh:
        json.dump({**traj.to_json(), "record": record}, fh, sort_keys=True)
    spans_gz = trace_dir / f"{name}.otel.jsonl.gz"
    with gzip.open(spans_gz, "wt", encoding="utf-8") as fh:
        fh.write(spans_tmp.read_text() if spans_tmp.exists() else "")
    spans_tmp.unlink(missing_ok=True)
    outcomes: dict[str, int] = {}
    for t in traj.turns:
        outcomes[t.outcome] = outcomes.get(t.outcome, 0) + 1
    return {
        "task": task,
        "seed": seed,
        "difficulty": difficulty,
        "trial": trial,
        "variant": config.name,
        "model": model,
        "reward": record.get("reward", 0.0),
        "hidden_passed": bool(record.get("hidden_passed", False)),
        "hidden_failures": record.get("hidden_failures", ["no record written"])[:5],
        "submitted": bool(record.get("submitted", False)),
        "turns": len(traj.turns),
        "outcomes": outcomes,
        "stop_reason": traj.stop_reason,
        "tokens": traj.tokens,
        "model_seconds": traj.seconds,
        "wall_seconds": wall,
        "cache_hits": sum(1 for t in traj.turns if t.cached),
        "trajectory": str(traj_path.name),
    }
