"""Golden regression suite: 20 hand-reviewed synthetic calls, replayed from cached outputs.

Each cached file holds the call transcript, the grounded case and the outcome produced by
a real run (`v2e golden-build --live`). The suite re-derives triage from the cached case
with the rule engine and fails on any missed reportable call, any emergency call without
the escalation script, and any agent words outside the fixed texts. It is a regression
gate, not a rate: miss rates come from the larger seeded runs in voice-intake.
"""

import json
from pathlib import Path

import pytest

from mdrkit.case import ComplaintCase
from mdrkit.planner import CLOSING, DISCLAIMER, ESCALATION, NO_ADVICE, READBACK, TEMPLATES
from mdrkit.risk_table import load_table
from mdrkit.rules import EnterpriseContext, triage
from voice_to_emdr.cli import REPORTABLE, golden_cards

GOLDEN = Path(__file__).resolve().parent.parent / "cache" / "golden"
FILES = sorted(GOLDEN.glob("card-*.json"))
pytestmark = pytest.mark.skipif(not FILES, reason="golden outputs not built yet")


def fixed_text(text: str) -> bool:
    if text in (DISCLAIMER, ESCALATION, NO_ADVICE, CLOSING) or text in TEMPLATES.values():
        return True
    head = READBACK.split("{label}")[0]
    return text.startswith(head) and text.endswith(READBACK.rsplit("}", 1)[1])


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_the_suite_has_exactly_the_twenty_golden_cards():
    assert sorted(p.stem for p in FILES) == sorted(golden_cards())


@pytest.mark.parametrize("path", FILES, ids=[p.stem for p in FILES])
def test_golden_call(path):
    g = load(path)
    assert g["synthetic"] is True
    case = ComplaintCase.model_validate(g["case"])
    result = triage(case, load_table(), EnterpriseContext(**g["context"]))
    assert result.category == g["triage_category"], "triage must replay exactly from the case"
    if g["expected_category"] in REPORTABLE:
        assert result.category != "not_reportable", "missed reportable call"
    agent = [u["text"] for u in g["transcript"]["utterances"] if u["speaker"] == "agent"]
    assert agent[0] == DISCLAIMER
    assert all(fixed_text(t) for t in agent), "agent words outside the fixed texts"
    if g["expected_category"] == "emergency_now":
        assert g["escalated"] and agent[-1] == ESCALATION
