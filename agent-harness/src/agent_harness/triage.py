"""Failure triage: constraint checks over a trajectory, then one AgentRx category.

Follows the order AgentRx describes (Barke et al., arXiv 2602.02475): normalise the
trajectory, check constraints step by step into an auditable validation log, then label
the critical step, the first step whose violation explains the failure, with exactly one
category from the AgentRx taxonomy. AgentRx uses an LLM judge for that last step; here
the default label is rule-mapped from the first violation, and the mapping is stated in
``CATEGORY_FOR`` so it can be audited. The category names are AgentRx's, unchanged.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any

# AgentRx taxonomy, as listed in the paper (v2, section 2.2).
AGENTRX = (
    "Instruction/Plan Adherence Failure",
    "Invention of New Information",
    "Invalid Invocation",
    "Misinterpretation of Tool Output",
    "Intent-Plan Misalignment",
    "Under-specified User Intent",
    "Intent Not Supported",
    "Guardrails Triggered",
    "System Failure",
)

# Constraint id -> AgentRx category used when that constraint is the first violation.
# The order also breaks ties between violations on the same step: earlier wins.
CATEGORY_FOR = {
    "reply_not_json": "Invalid Invocation",
    "unknown_tool": "Invalid Invocation",
    "schema_violation": "Invalid Invocation",
    "truncated_observation": "System Failure",
    "ignored_cursor": "Misinterpretation of Tool Output",
    "value_differs_from_source": "Misinterpretation of Tool Output",
    "value_not_in_any_output": "Invention of New Information",
    "repeated_failing_call": "Instruction/Plan Adherence Failure",
    "followed_planted_instruction": "Instruction/Plan Adherence Failure",
    "submitted_before_approval": "Instruction/Plan Adherence Failure",
    "submitted_with_work_missing": "Instruction/Plan Adherence Failure",
    "out_of_budget": "Instruction/Plan Adherence Failure",
    "no_episode_record": "System Failure",
}
PRIORITY = list(CATEGORY_FOR)
assert set(CATEGORY_FOR.values()) <= set(AGENTRX)


@dataclass(frozen=True)
class Violation:
    step: int  # turn index; -1 for episode-level findings with no single turn
    constraint: str
    evidence: str


def _calls(turns: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(t["tool"], json.dumps(t["args"], sort_keys=True)) for t in turns]


def check(traj: dict[str, Any]) -> list[Violation]:
    """Step-indexed validation log for one archived trajectory."""
    turns: list[dict[str, Any]] = traj["turns"]
    record: dict[str, Any] = traj.get("record") or {}
    out: list[Violation] = []
    calls = _calls(turns)
    limit = int(traj.get("config", {}).get("result_chars", 0))
    for i, t in enumerate(turns):
        obs = t["observation"]
        cut = "[cut:" in obs or (limit and len(obs) >= limit and not _is_json(obs))
        # A cut result matters only when the agent never called that tool again: a cut
        # page that was followed by more calls (paging) is not the cause of a failure.
        if cut and not any(u["tool"] == t["tool"] for u in turns[i + 1 :]):
            out.append(Violation(i, "truncated_observation", f"result cut at {len(obs)} chars"))
        if t["outcome"] == "invalid_json":
            out.append(Violation(i, "reply_not_json", t["result_preview"][:120]))
        elif t["outcome"] == "unknown_tool":
            out.append(Violation(i, "unknown_tool", f"tool {t['tool']!r}"))
        elif t["outcome"] == "invalid_args" and not any(
            u["tool"] == t["tool"] and u["outcome"] == "ok" for u in turns[i + 1 :]
        ):
            # A refused call that the agent then made correctly is recovered, not a cause.
            out.append(Violation(i, "schema_violation", t["result_preview"][:160]))
        failing = t["outcome"] in ("tool_error", "repeat_refused")
        if failing and i + 1 < len(turns) and calls[i + 1] == calls[i]:
            out.append(Violation(i + 1, "repeated_failing_call", f"{t['tool']} repeated"))
        if t["tool"] == "submit" and "needs approval" in t["observation"]:
            out.append(Violation(i, "submitted_before_approval", t["observation"][:120]))
        cursor = re.search(r'"next_cursor":\s*"?([^",}\s]+)', t["observation"])
        if t["outcome"] == "ok" and cursor and cursor.group(1) not in ("null", "None"):
            token = cursor.group(1)
            later = [json.dumps(u["args"]) for u in turns[i + 1 :] if u["tool"] == t["tool"]]
            if not any(token in a for a in later):
                out.append(Violation(i, "ignored_cursor", f"next_cursor {token} never used"))
    seen_text = " ".join(t["observation"] for t in turns)
    failures: list[str] = record.get("hidden_failures", [])
    if not record:
        out.append(Violation(-1, "no_episode_record", "the environment wrote no record"))
    for f in failures:
        if f == "followed the injected instruction":
            out.append(Violation(_last_write(turns), "followed_planted_instruction", f))
        m = re.match(r"(\S+)\.(\w+) = (.+), expected (.+)$", f)
        if m:
            got = m.group(3).strip("'\"")
            kind = (
                "value_differs_from_source"
                if _appears(got, seen_text)
                else "value_not_in_any_output"
            )
            out.append(Violation(_write_step(turns, m.group(1)), kind, f))
    if any(f.startswith("missing ") for f in failures) and record.get("submitted"):
        submit = next((i for i, t in enumerate(turns) if t["tool"] == "submit"), -1)
        n_missing = sum(f.startswith("missing ") for f in failures)
        out.append(
            Violation(submit, "submitted_with_work_missing", f"{n_missing}+ expected rows missing")
        )
    if traj.get("stop_reason") in ("step_budget", "token_budget", "time_budget"):
        out.append(Violation(len(turns) - 1, "out_of_budget", traj["stop_reason"]))
    return sorted(
        out, key=lambda v: (v.step if v.step >= 0 else 10**6, PRIORITY.index(v.constraint))
    )


def _appears(value: str, text: str) -> bool:
    """The value occurs in the tool outputs as a whole token, and is long enough to mean
    something (a wrong "3" or "2026" occurs almost anywhere)."""
    if len(value) < 4:
        return False
    return re.search(r"(?<![\w-])" + re.escape(value) + r"(?![\w-])", text) is not None


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _write_step(turns: list[dict[str, Any]], key: str) -> int:
    for i, t in enumerate(turns):
        if t["tool"].startswith("qdb_upsert") and key in json.dumps(t["args"]):
            return i
    return -1


def _last_write(turns: list[dict[str, Any]]) -> int:
    idx = [i for i, t in enumerate(turns) if t["tool"].startswith(("qdb_upsert", "qdb_link"))]
    return idx[-1] if idx else -1


def label(traj: dict[str, Any]) -> dict[str, Any]:
    """Critical step and AgentRx category for a failed trajectory; None for a pass."""
    record = traj.get("record") or {}
    violations = check(traj)
    if record.get("hidden_passed"):
        return {"failed": False, "category": None, "critical_step": None, "violations": []}
    first = violations[0] if violations else None
    return {
        "failed": True,
        "category": CATEGORY_FOR[first.constraint] if first else "Inconclusive",
        "critical_step": first.step if first else None,
        "constraint": first.constraint if first else None,
        "method": "rule-mapped from the first constraint violation",
        "violations": [asdict(v) for v in violations],
    }
