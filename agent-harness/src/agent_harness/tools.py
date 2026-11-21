"""Tool specifications, argument validation and tool-result shaping.

Tools reach the loop as plain specs (name, description, JSON Schema for the arguments),
whether they come from an MCP server or from local code. Validation runs before a call,
so a malformed call costs the agent a step but never reaches the system behind the tool.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object"})

    def brief(self) -> dict[str, Any]:
        props = self.input_schema.get("properties", {})
        return {
            "name": self.name,
            "description": self.description,
            "args": {k: v.get("type", "any") for k, v in props.items()},
            "required": self.input_schema.get("required", []),
        }


def validate_args(spec: ToolSpec, args: Any) -> list[str]:
    """Return human-readable problems with ``args``; empty when the call is valid."""
    if not isinstance(args, dict):
        return ["args must be a JSON object"]
    try:
        validator = Draft202012Validator(spec.input_schema)
    except SchemaError as exc:
        return [f"tool {spec.name} has an invalid schema: {exc.message}"]
    problems = []
    for err in sorted(validator.iter_errors(args), key=lambda e: list(e.path)):
        where = ".".join(str(p) for p in err.path) or "args"
        problems.append(f"{where}: {err.message}")
    return problems[:5]


def compact(obj: Any) -> Any:
    """Drop null fields and put scalars before containers, recursively."""
    if isinstance(obj, dict):
        items = [(k, compact(v)) for k, v in obj.items() if v is not None]
        scalars = sorted((kv for kv in items if not isinstance(kv[1], dict | list)), key=str)
        nested = sorted((kv for kv in items if isinstance(kv[1], dict | list)), key=str)
        return dict(scalars + nested)
    if isinstance(obj, list):
        return [compact(x) for x in obj]
    return obj


def render_result(result: Any, *, limit: int, shaped: bool) -> str:
    """Serialise a tool result for the model, cut at ``limit`` characters.

    The unshaped form is plain JSON cut at the limit. The shaped form drops nulls, puts
    short fields (cursors, counts, errors) first and uses compact separators, so the cut
    falls inside long lists rather than before the fields that say how to continue; the
    cut is marked so the model knows the result is partial.
    """
    if not shaped:
        return json.dumps(result)[:limit]
    text = json.dumps(compact(result), separators=(",", ":"), ensure_ascii=False)
    if len(text) <= limit:
        return text
    return text[: limit - 40] + f"... [cut: {len(text)} chars in full]"
