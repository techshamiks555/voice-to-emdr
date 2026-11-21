"""Canary demonstration with local stub endpoints (fixtures, no model).

Two runs: a candidate that returns broken JSON for about a third of requests, which the
e-process catches and rolls back, and a healthy candidate that clears every step and
stops at "awaiting approval". The stubs bind to 127.0.0.1 and stop when the run ends.
"""

from __future__ import annotations

import hashlib
import json
import random
import socket
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

from loopkit import hardware
from loopkit.cache import canonical_json
from release_gate.canary import CanaryPlan, run_canary

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
PROMPTS = [f"synthetic request {i}" for i in range(20)]


def stub(fail_rate: float, seed: int) -> FastAPI:
    app = FastAPI()
    rng = random.Random(seed)
    lock = threading.Lock()

    @app.post("/v1/chat/completions")
    def chat(body: dict[str, Any]) -> dict[str, Any]:
        with lock:
            bad = rng.random() < fail_rate
        text = '{"ok": tru' if bad else '{"ok": true}'
        return {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 5},
        }

    return app


def _serve(app: FastAPI) -> tuple[uvicorn.Server, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}"


def canary_demo(raw: Path, run_date: str, commit: str) -> dict[str, dict[str, Any]]:
    plan = CanaryPlan()
    cases = {"faulty-candidate": 0.3, "healthy-candidate": 0.0}
    config = {"plan": plan.__dict__, "cases": cases, "baseline_fail_rate": 0.0}
    meta = {
        "run_date": run_date,
        "git_commit": commit,
        "hardware": hardware.summary(use_gpu=False),
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
    }
    results: dict[str, dict[str, Any]] = {}
    base_server, base_url = _serve(stub(0.0, 1))
    try:
        for name, rate in cases.items():
            cand_server, cand_url = _serve(stub(rate, 2))
            try:
                run = run_canary(base_url, cand_url, PROMPTS, SCHEMA, plan)
            finally:
                cand_server.should_exit = True
            results[name] = {
                "name": name,
                "seed": plan.seed,
                "candidate_fail_rate": rate,
                "outcome": run.outcome,
                "rolled_back_at": run.rolled_back_at,
                "events": run.events,
                "requests": run.requests,
            }
    finally:
        base_server.should_exit = True
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for r in results.values():
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    return results
