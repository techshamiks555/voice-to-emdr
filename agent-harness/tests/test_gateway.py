"""The gateway against stub OpenAI-compatible backends served over real local sockets.

The stubs are fixtures: one answers with invalid JSON, one with valid JSON, one fails
with HTTP 500. They let the routing, fallback, escalation, budget and cache logic run
end to end without a model.
"""

import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from agent_harness.gateway import Backend, Gateway, KeyBudget, Route, create_app, key_hash
from loopkit.trace import Tracer, read_spans

DIGEST = "sha256:" + "0" * 64
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def stub():
    app = FastAPI()
    hits = {"stub-bad": 0, "stub-good": 0, "stub-down": 0}

    @app.post("/v1/chat/completions")
    def chat(body: dict):
        model = body["model"]
        hits[model] += 1
        if model == "stub-down":
            return JSONResponse({"error": "down"}, status_code=500)
        text = "not json" if model == "stub-bad" else '{"ok": true}'
        return {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 5},
        }

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", hits
    server.should_exit = True


def make_gateway(stub_url, tmp_path, budget=10_000):
    backends = {
        name: Backend(name, f"openai-compatible/{name}@{DIGEST}#none", base_url=stub_url, timeout=5)
        for name in ("stub-bad", "stub-good", "stub-down")
    }
    routes = {
        "escalate": Route("escalate", ("stub-bad", "stub-good")),
        "fallback": Route("fallback", ("stub-down", "stub-good")),
        "dead": Route("dead", ("stub-down",)),
    }
    keys = {key_hash("test-key"): KeyBudget("tester", budget)}
    tracer = Tracer(tmp_path / "spans.jsonl", service_name="gateway-test")
    return Gateway(backends, routes, keys, tmp_path / "cache", tracer)


def body(model, seed=0, schema=SCHEMA):
    b = {"model": model, "messages": [{"role": "user", "content": "hi"}], "seed": seed}
    if schema:
        b["response_format"] = {"type": "json_schema", "json_schema": {"schema": schema}}
    return b


def test_invalid_structured_output_escalates_and_both_attempts_are_charged(stub, tmp_path):
    url, _ = stub
    gw = make_gateway(url, tmp_path)
    status, out = gw.complete("test-key", body("escalate"))
    assert status == 200 and out["choices"][0]["message"]["content"] == '{"ok": true}'
    assert [a["outcome"] for a in out["x_gateway"]["attempts"]] == ["invalid_output", "ok"]
    assert gw.keys[key_hash("test-key")].spent == 110
    span = read_spans(tmp_path / "spans.jsonl")[-1]
    attrs = {a["key"]: a["value"] for a in span["attributes"]}
    assert span["name"] == "chat escalate"
    assert attrs["gen_ai.operation.name"] == {"stringValue": "chat"}
    assert attrs["v2e.gateway.backend"] == {"stringValue": "stub-good"}


def test_backend_errors_fall_back_and_a_dead_route_returns_502(stub, tmp_path):
    url, _ = stub
    gw = make_gateway(url, tmp_path)
    status, out = gw.complete("test-key", body("fallback", seed=1))
    assert status == 200
    assert [a["outcome"] for a in out["x_gateway"]["attempts"]] == ["error", "ok"]
    status, out = gw.complete("test-key", body("dead", seed=2))
    assert status == 502 and out["x_gateway"]["attempts"][0]["error"] == "HTTPError"


def test_identical_requests_are_served_from_the_cache(stub, tmp_path):
    url, hits = stub
    gw = make_gateway(url, tmp_path)
    before = hits["stub-good"]
    gw.complete("test-key", body("stub-good", seed=7))
    status, out = gw.complete("test-key", body("stub-good", seed=7))
    assert status == 200 and out["x_gateway"]["attempts"][0]["cache_hit"] is True
    assert hits["stub-good"] == before + 1


def test_keys_and_budgets_over_http(stub, tmp_path):
    url, _ = stub
    gw = make_gateway(url, tmp_path, budget=120)
    client = TestClient(create_app(gw))
    assert client.post("/v1/chat/completions", json=body("stub-good")).status_code == 401
    auth = {"Authorization": "Bearer test-key"}
    small = {**body("stub-good", seed=3), "max_tokens": 20}
    ok = client.post("/v1/chat/completions", json=small, headers=auth)
    assert ok.status_code == 200 and ok.json()["usage"]["total_tokens"] == 55
    # 55 of 120 spent: the next request's reservation (a high prompt estimate plus
    # max_tokens) does not fit, so it is refused before any backend is called.
    refused = client.post("/v1/chat/completions", json={**small, "seed": 4}, headers=auth)
    assert refused.status_code == 429
    assert client.post("/v1/chat/completions", json=body("nope"), headers=auth).status_code in (
        404,
        429,
    )
    assert {m["id"] for m in client.get("/v1/models").json()["data"]} >= {"escalate", "stub-good"}


def test_output_that_never_matches_the_schema_is_a_502(stub, tmp_path):
    url, _ = stub
    gw = make_gateway(url, tmp_path)
    status, out = gw.complete("test-key", body("stub-bad", seed=9))
    assert status == 502 and out["x_gateway"]["attempts"][0]["outcome"] == "invalid_output"


def test_concurrent_requests_cannot_overspend_the_budget(stub, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    url, _ = stub
    gw = make_gateway(url, tmp_path, budget=300)
    reqs = [{**body("stub-good", seed=100 + i), "max_tokens": 20} for i in range(20)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = [s for s, _ in pool.map(lambda b: gw.complete("test-key", b), reqs)]
    assert gw.keys[key_hash("test-key")].spent <= 300
    assert statuses.count(200) >= 1 and 429 in statuses
