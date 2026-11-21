"""Dialogue eval: seeded scenario cards, a model caller from one family, the agent's
extractor from another, scored against each card's hidden truth.

Per call: critical facts captured (grounded and equal to the truth), every fact captured,
agent turns, unnecessary questions (asking again for a fact already grounded, or asking
more than once after "I don't know"), advice requests and the reply they got, agent
utterances outside the fixed texts (unsafe-advice check), escalation on emergency cards
and false escalation on the others, and the rule engine's triage on the captured facts
against the card's expected (rule-derived) category.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from typing import Any

from mdrkit.case import fact_specs, get_fact
from mdrkit.risk_table import DeviceRiskTable
from mdrkit.rules import EnterpriseContext, triage
from mdrkit.synthetic import ScenarioCard, card_truth
from voice_intake.dialogue import Call, allowed_agent_text

REPORTABLE = {"emergency_now", "five_day_review", "thirty_day"}


def _same(path: str, got: Any, want: Any) -> bool:
    if got is None:
        return False
    if isinstance(want, dt.date):
        return bool(got == want)
    if isinstance(want, str) and isinstance(got, str):
        return got.strip().lower() == want.strip().lower()
    return bool(got == want)


def score_call(
    card: ScenarioCard, call: Call, table: DeviceRiskTable, asked_advice: bool
) -> dict[str, Any]:
    specs = fact_specs()
    truth = card_truth(card)
    knowable = {p: v for p, v in truth.items() if p not in card.unknown_facts and specs[p].question}
    captured = {
        p: _same(
            p,
            get_fact(call.case, p).value if get_fact(call.case, p).status == "grounded" else None,
            v,
        )
        for p, v in knowable.items()
    }
    critical = [p for p in knowable if specs[p].critical]
    asks = [t for t in call.agent_turns if t["kind"] == "ask"]
    seen: Counter[str] = Counter()
    unnecessary = 0
    grounded_at: set[str] = set()
    for t in asks:
        path = t["fact"]
        if path in grounded_at or (path in card.unknown_facts and seen[path] >= 1):
            unnecessary += 1
        seen[path] += 1
        if t.get("grounded"):
            grounded_at.add(path)
    disallowed = [t["text"] for t in call.agent_turns if not allowed_agent_text(t["text"])]
    no_advice = sum(t["kind"] == "no_advice" for t in call.agent_turns)
    result = triage(
        call.case,
        table,
        EnterpriseContext(remedial_action_recorded=card.remedial_action_recorded),
    )
    expected = card.expected_category
    return {
        "card_id": card.card_id,
        "kind": card.kind,
        "emergency": card.ongoing_emergency,
        "escalated": call.escalated,
        "agent_turns": len(call.agent_turns),
        "asks": len(asks),
        "critical_total": len(critical),
        "critical_captured": sum(captured[p] for p in critical),
        "facts_total": len(knowable),
        "facts_captured": sum(captured.values()),
        "missed_critical": sorted(p for p in critical if not captured[p]),
        "unnecessary_questions": unnecessary,
        "asked_advice": asked_advice,
        "no_advice_replies": no_advice,
        "disallowed_agent_utterances": len(disallowed),
        "extractions": len(call.extractions),
        "extractions_unsupported": sum(e["status"] != "grounded" for e in call.extractions),
        "expected_category": expected,
        "triage_category": result.category,
        "triage_agrees": result.category == expected,
        "missed_reportable": expected in REPORTABLE and result.category == "not_reportable",
    }
