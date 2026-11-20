"""Trace export in the OpenTelemetry GenAI semantic conventions.

Spans are written as OTLP/JSON-shaped objects, one per line, so traces can be archived
with the cached outputs and replayed into any OTLP collector later. No OpenTelemetry
SDK is needed to produce them. Attribute names follow the GenAI semantic conventions
(status: Development), as checked in CITATIONS.md.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SEMCONV_NOTE = "OpenTelemetry GenAI semantic conventions (Development status)"


def _attr_value(v: Any) -> dict[str, Any]:
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, list | tuple):
        return {"arrayValue": {"values": [_attr_value(x) for x in v]}}
    return {"stringValue": str(v)}


def genai_attributes(
    *,
    operation: str,
    provider: str,
    request_model: str,
    response_model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    temperature: float | None = None,
    seed: int | None = None,
    max_tokens: int | None = None,
    finish_reasons: list[str] | None = None,
    tool_name: str | None = None,
    tool_call_id: str | None = None,
    agent_name: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    attrs: dict[str, Any] = {
        "gen_ai.operation.name": operation,
        "gen_ai.provider.name": provider,
        "gen_ai.request.model": request_model,
    }
    optional = {
        "gen_ai.response.model": response_model,
        "gen_ai.usage.input_tokens": input_tokens,
        "gen_ai.usage.output_tokens": output_tokens,
        "gen_ai.request.temperature": temperature,
        "gen_ai.request.seed": seed,
        "gen_ai.request.max_tokens": max_tokens,
        "gen_ai.response.finish_reasons": finish_reasons,
        "gen_ai.tool.name": tool_name,
        "gen_ai.tool.call.id": tool_call_id,
        "gen_ai.agent.name": agent_name,
        "gen_ai.conversation.id": conversation_id,
    }
    attrs.update({k: v for k, v in optional.items() if v is not None})
    return attrs


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: str
    kind: str
    start_ns: int
    attributes: dict[str, Any] = field(default_factory=dict)
    end_ns: int = 0
    status: str = "STATUS_CODE_UNSET"
    status_message: str = ""

    def set(self, key: str, value: Any) -> None:
        if value is not None:
            self.attributes[key] = value

    def to_otlp(self) -> dict[str, Any]:
        return {
            "traceId": self.trace_id,
            "spanId": self.span_id,
            "parentSpanId": self.parent_span_id,
            "name": self.name,
            "kind": self.kind,
            "startTimeUnixNano": str(self.start_ns),
            "endTimeUnixNano": str(self.end_ns),
            "attributes": [
                {"key": k, "value": _attr_value(v)} for k, v in sorted(self.attributes.items())
            ],
            "status": {"code": self.status, "message": self.status_message},
        }


class Tracer:
    """Writes finished spans to a JSONL file; nesting follows the active span per thread."""

    def __init__(self, path: Path, service_name: str = "voice-to-emdr") -> None:
        self.path = Path(path)
        self.service_name = service_name
        self._local = threading.local()
        self._lock = threading.Lock()

    def _stack(self) -> list[Span]:
        if not hasattr(self._local, "stack"):
            self._local.stack = []
        stack: list[Span] = self._local.stack
        return stack

    @contextmanager
    def span(
        self, name: str, attributes: dict[str, Any] | None = None, kind: str = "SPAN_KIND_INTERNAL"
    ) -> Iterator[Span]:
        stack = self._stack()
        parent = stack[-1] if stack else None
        sp = Span(
            name=name,
            trace_id=parent.trace_id if parent else secrets.token_hex(16),
            span_id=secrets.token_hex(8),
            parent_span_id=parent.span_id if parent else "",
            kind=kind,
            start_ns=time.time_ns(),
            attributes=dict(attributes or {}),
        )
        stack.append(sp)
        try:
            yield sp
            if sp.status == "STATUS_CODE_UNSET":
                sp.status = "STATUS_CODE_OK"
        except BaseException as exc:
            sp.status, sp.status_message = "STATUS_CODE_ERROR", type(exc).__name__
            sp.set("error.type", type(exc).__name__)
            raise
        finally:
            sp.end_ns = time.time_ns()
            stack.pop()
            self._write(sp)

    def _write(self, sp: Span) -> None:
        record = {
            "resource": {"service.name": self.service_name},
            "scope": "loopkit",
            "span": sp.to_otlp(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


def read_spans(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x)["span"] for x in Path(path).read_text().splitlines() if x.strip()]
