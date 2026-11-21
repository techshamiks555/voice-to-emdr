"""Gateway overhead: latency through the gateway against the same backend called directly.

The backend is a local stub that answers instantly, so the measured difference is the
gateway's own cost (routing, budget, cache lookup and write, schema check, trace span).
Three scenarios, each over repeated runs: direct to the stub, through the gateway with
a cache miss (a fresh seed per request), and through the gateway with a cache hit.
Everything binds to 127.0.0.1.
"""

from __future__ import annotations

import secrets
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI

from agent_harness.gateway import Backend, Gateway, KeyBudget, Route, create_app, key_hash
from loopkit.trace import Tracer

DIGEST = "sha256:" + "0" * 64
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _serve(app: Any) -> tuple[uvicorn.Server, str]:
    port = _port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}"


def stub_app() -> FastAPI:
    app = FastAPI()

    @app.post("/v1/chat/completions")
    def chat(body: dict[str, Any]) -> dict[str, Any]:
        return {
            "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 5},
        }

    return app


def run_bench(runs: int = 5, requests: int = 200) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    key = secrets.token_urlsafe(16)
    with tempfile.TemporaryDirectory() as tmp:
        stub, stub_url = _serve(stub_app())
        backend = Backend("stub", f"openai-compatible/stub@{DIGEST}#none", base_url=stub_url)
        gw = Gateway(
            {"stub": backend},
            {"auto": Route("auto", ("stub",))},
            {key_hash(key): KeyBudget("bench", 10**12)},
            Path(tmp) / "cache",
            Tracer(Path(tmp) / "spans.jsonl", service_name="gateway-bench"),
        )
        gw_server, gw_url = _serve(create_app(gw))
        auth = {"Authorization": f"Bearer {key}"}
        try:
            with httpx.Client(timeout=30) as http:

                def payload(seed: int) -> dict[str, Any]:
                    return {
                        "model": "auto",
                        "messages": [{"role": "user", "content": "ping"}],
                        "seed": seed,
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {"schema": SCHEMA},
                        },
                    }

                http.post(f"{gw_url}/v1/chat/completions", json=payload(-1), headers=auth)
                seed = 0
                for run in range(runs):
                    for scenario in ("direct", "gateway_cache_miss", "gateway_cache_hit"):
                        for i in range(requests):
                            if scenario == "direct":
                                url, body, headers = (
                                    f"{stub_url}/v1/chat/completions",
                                    {**payload(0), "model": "stub"},
                                    {},
                                )
                            elif scenario == "gateway_cache_miss":
                                seed += 1
                                url, body, headers = (
                                    f"{gw_url}/v1/chat/completions",
                                    payload(seed),
                                    auth,
                                )
                            else:
                                url, body, headers = (
                                    f"{gw_url}/v1/chat/completions",
                                    payload(-1),
                                    auth,
                                )
                            t0 = time.perf_counter()
                            r = http.post(url, json=body, headers=headers)
                            ms = (time.perf_counter() - t0) * 1000.0
                            rows.append(
                                {
                                    "scenario": scenario,
                                    "run": run,
                                    "i": i,
                                    "ms": round(ms, 4),
                                    "status": r.status_code,
                                }
                            )
        finally:
            gw_server.should_exit = True
            stub.should_exit = True
    return rows
