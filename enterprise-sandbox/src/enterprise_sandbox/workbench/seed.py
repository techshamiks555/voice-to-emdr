"""Seed the Workbench with synthetic cases built from mdrkit's simulated calls.

The extraction here is the simulated call's gold extraction run through the grounding
verifier, recorded under a system actor named for what it is (fixture extraction from
synthetic gold), never as model output. Product runs replace it with real model output.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from mdrkit.case import ComplaintCase, apply_extraction
from mdrkit.grounding import verify_case
from mdrkit.risk_table import load_table
from mdrkit.synthetic import ScenarioCard, generate_cards, simulate_call
from mdrkit.transcript import Transcript

FIXTURE_ACTOR = "system:fixture-extraction"


def synthetic_case(card: ScenarioCard) -> tuple[ComplaintCase, Transcript]:
    call = simulate_call(card)
    case = ComplaintCase(case_id=card.card_id, aware_at=dt.datetime.fromisoformat(card.aware_at))
    case = apply_extraction(case, call.gold)
    case = verify_case(case, call.transcript)
    return case, call.transcript


def cards_by_kind(seed: int = 5, n: int = 60) -> dict[str, list[ScenarioCard]]:
    out: dict[str, list[ScenarioCard]] = {}
    for c in generate_cards(n, seed, load_table()):
        out.setdefault(c.kind, []).append(c)
    return out


def context_for(card: ScenarioCard) -> dict[str, Any]:
    return {"remedial_action_recorded": card.remedial_action_recorded, "fda_written_request": False}
