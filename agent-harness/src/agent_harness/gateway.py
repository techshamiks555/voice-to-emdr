"""An OpenAI-compatible LLM gateway: routes, fallbacks, escalation, token budgets, cache, traces.

Clients send ``POST /v1/chat/completions`` with a route name as ``model``. A route is an
ordered chain of backends. The gateway tries the first; on an error or timeout it falls
back to the next; when the request asks for structured output and the reply does not
validate against the schema, it escalates to the next backend. Every attempt is charged
to the caller's token budget, so escalation shows up as cost. Responses come from the
loopkit cache when the identical request was answered before. API keys are stored only
as SHA-256 hashes. Bind it to localhost; it is not hardened for public exposure.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator

from loopkit.client import ModelClient
from loopkit.trace import Tracer, genai_attributes


@dataclass(frozen=True)
class Backend:
    name: str
    snapshot: str
    base_url: str | None = None
    timeout: float = 120.0
    cost_weight: float = 1.0  # relative cost per token used for reporting, not dollars


@dataclass(frozen=True)
class Route:
    name: str
    chain: tuple[str, ...]
    escalate_on_invalid: bool = True


@dataclass
class KeyBudget:
    name: str
    max_tokens: int
    spent: int = 0
    reserved: int = 0  # held by attempts in flight, so concurrent requests cannot overspend


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class Gateway:
    backends: dict[str, Backend]
    routes: dict[str, Route]
    keys: dict[str, KeyBudget]  # SHA-256 of the key -> budget
    cache_dir: Path
    tracer: Tracer | None = None
    _clients: dict[str, ModelClient] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def client(self, name: str) -> ModelClient:
        if name not in self._clients:
            b = self.backends[name]
            self._clients[name] = ModelClient(
                b.snapshot, self.cache_dir / name, base_url=b.base_url, timeout=b.timeout
            )
        return self._clients[name]

    def chain_for(self, model: str) -> Route | None:
        if model in self.routes:
            return self.routes[model]
        if model in self.backends:
            return Route(model, (model,), escalate_on_invalid=False)
        return None

    def complete(self, api_key: str | None, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        budget = self.keys.get(key_hash(api_key or ""))
        if budget is None:
            return 401, {"error": {"message": "unknown API key", "type": "auth"}}
        with self._lock:
            if budget.spent + budget.reserved >= budget.max_tokens:
                return 429, {"error": {"message": "token budget exhausted", "type": "budget"}}
        route = self.chain_for(str(body.get("model", "")))
        if route is None:
            return 404, {"error": {"message": f"unknown model {body.get('model')!r}"}}
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return 400, {"error": {"message": "messages must be a non-empty list"}}
        schema = None
        fmt = body.get("response_format") or {}
        if fmt.get("type") == "json_schema":
            schema = (fmt.get("json_schema") or {}).get("schema")
        elif fmt.get("type") == "json_object":
            schema = {"type": "object"}
        attempts: list[dict[str, Any]] = []
        attrs = genai_attributes(
            operation="chat",
            provider="openai-compatible",
            request_model=route.name,
            temperature=float(body.get("temperature", 0.0)),
            seed=int(body.get("seed", 0)),
            max_tokens=body.get("max_tokens"),
        )
        cm = self.tracer.span(f"chat {route.name}", attrs) if self.tracer else nullcontext()
        with cm as span:
            # A deliberately high estimate (half a token per character plus chat-template
            # overhead) so the reservation is an upper bound and the budget a hard cap.
            prompt_estimate = sum(len(str(m.get("content", ""))) for m in messages) // 2 + 64
            hold = prompt_estimate + int(body.get("max_tokens") or 1024)
            invalid_attempt: tuple[str, Any] | None = None
            for i, name in enumerate(route.chain):
                last = i == len(route.chain) - 1
                with self._lock:
                    if budget.spent + budget.reserved + hold > budget.max_tokens:
                        attempts.append({"backend": name, "outcome": "budget_exhausted"})
                        return 429, {
                            "error": {"message": "token budget exhausted", "type": "budget"},
                            "x_gateway": {"route": route.name, "attempts": attempts},
                        }
                    budget.reserved += hold
                t0 = time.monotonic()
                try:
                    res = self.client(name).chat(
                        [{"role": m["role"], "content": m["content"]} for m in messages],
                        temperature=float(body.get("temperature", 0.0)),
                        seed=int(body.get("seed", 0)),
                        max_tokens=body.get("max_tokens"),
                        json_schema=schema,
                        purpose=f"gateway {route.name}",
                    )
                except Exception as exc:  # any backend failure moves to the next backend
                    with self._lock:
                        budget.reserved -= hold
                    attempts.append(
                        {
                            "backend": name,
                            "outcome": "error",
                            "error": type(exc).__name__,
                            "seconds": round(time.monotonic() - t0, 4),
                        }
                    )
                    continue
                tokens = res.input_tokens + res.output_tokens
                with self._lock:
                    budget.reserved -= hold
                    budget.spent += tokens
                valid = True
                if schema is not None:
                    try:
                        valid = not any(
                            True
                            for _ in Draft202012Validator(schema).iter_errors(json.loads(res.text))
                        )
                    except ValueError:
                        valid = False
                attempt = {
                    "backend": name,
                    "outcome": "ok" if valid else "invalid_output",
                    "tokens": tokens,
                    "cost_units": round(tokens * self.backends[name].cost_weight, 2),
                    "cache_hit": res.cached,
                    "seconds": round(time.monotonic() - t0, 4),
                }
                attempts.append(attempt)
                if not valid and route.escalate_on_invalid and not last:
                    continue
                if not valid:
                    invalid_attempt = (name, res)
                    break
                if span is not None:
                    span.set("gen_ai.response.model", self.backends[name].snapshot)
                    span.set("gen_ai.usage.input_tokens", res.input_tokens)
                    span.set("gen_ai.usage.output_tokens", res.output_tokens)
                    span.set("v2e.gateway.backend", name)
                    span.set("v2e.gateway.attempts", len(attempts))
                    span.set("v2e.cache_hit", res.cached)
                return 200, {
                    "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": self.backends[name].snapshot,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": res.text},
                            "finish_reason": res.finish_reason,
                        }
                    ],
                    "usage": {
                        "prompt_tokens": res.input_tokens,
                        "completion_tokens": res.output_tokens,
                        "total_tokens": tokens,
                    },
                    "x_gateway": {"route": route.name, "attempts": attempts},
                }
            if span is not None:
                span.set(
                    "error.type", "invalid_output" if invalid_attempt else "all_backends_failed"
                )
                span.set("v2e.gateway.attempts", len(attempts))
            if invalid_attempt is not None:
                return 502, {
                    "error": {"message": "no backend returned output that matches the schema"},
                    "x_gateway": {"route": route.name, "attempts": attempts},
                }
            return 502, {
                "error": {"message": "every backend failed"},
                "x_gateway": {"attempts": attempts},
            }


def create_app(gateway: Gateway) -> FastAPI:
    app = FastAPI(title="agent-harness LLM gateway (local)")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/models")
    def models() -> dict[str, Any]:
        names = sorted(set(gateway.routes) | set(gateway.backends))
        return {"object": "list", "data": [{"id": n, "object": "model"} for n in names]}

    @app.post("/v1/chat/completions")
    def chat(
        body: dict[str, Any], authorization: str | None = Header(default=None)
    ) -> JSONResponse:
        key = authorization.removeprefix("Bearer ").strip() if authorization else None
        status, payload = gateway.complete(key, body)
        return JSONResponse(payload, status_code=status)

    return app
