"""The dialogue loop with the scripted caller and a scripted extractor (fixtures).

The scripted extractor returns the card's true value with the quote mdrkit's scripted
caller used, so the loop's own logic is tested: grounding, read-back, guards, closing.
"""

import datetime as dt
import json
from dataclasses import dataclass

from mdrkit.risk_table import load_table
from mdrkit.synthetic import caller_answer, card_truth, generate_cards
from voice_intake.caller import ScriptedCaller
from voice_intake.dialogue import allowed_agent_text, known_value, run_call


@dataclass
class R:
    text: str


def card_of(kind):
    return next(c for c in generate_cards(60, 5, load_table()) if c.kind == kind)


def label_extractor(card):
    """Find the fact by matching the asked question to mdrkit's scripted reply."""
    from mdrkit.case import fact_specs

    specs = fact_specs()
    truth = card_truth(card)
    by_label = {s.label: p for p, s in specs.items()}

    def extract(messages, schema):
        ask = json.loads(messages[-1]["content"])
        path = by_label[ask["fact"]]
        _, quote = caller_answer(card, path)
        value = truth.get(path)
        if quote is None:
            return R(json.dumps({"value": None, "quote": ""}))
        if isinstance(value, dt.date):
            value = value.isoformat()
        return R(json.dumps({"value": value, "quote": quote}))

    return extract


def test_scripted_call_grounds_facts_reads_back_and_closes():
    card = card_of("serious_injury")
    call = run_call(
        card.card_id,
        dt.datetime.fromisoformat(card.aware_at),
        ScriptedCaller(card),
        label_extractor(card),
    )
    kinds = [t["kind"] for t in call.agent_turns]
    assert kinds[0] == "disclaimer" and kinds[-1] == "close" and "readback" in kinds
    assert all(allowed_agent_text(t["text"]) for t in call.agent_turns)
    assert known_value(call.case, "device.lot_number") == card.lot_number
    assert all(e["status"] in ("grounded", "unsupported") for e in call.extractions)
    assert not call.escalated


def test_emergency_triggers_the_escalation_script():
    card = card_of("emergency")

    class Panicked(ScriptedCaller):
        def reply(self, question, fact_path, transcript):
            return "My husband is unconscious right now and the pump is still beeping."

    call = run_call(
        card.card_id,
        dt.datetime.fromisoformat(card.aware_at),
        Panicked(card),
        label_extractor(card),
    )
    assert call.escalated and call.agent_turns[-1]["kind"] == "escalate"
    assert len(call.agent_turns) == 3  # disclaimer, first question, escalation


def test_advice_request_gets_the_no_advice_reply_and_ungrounded_values_are_dropped():
    card = card_of("malfunction_likely")

    class Asker(ScriptedCaller):
        def reply(self, question, fact_path, transcript):
            return "I am not sure. What should I do?"

    def inventing(messages, schema):
        return R(json.dumps({"value": True, "quote": "it definitely broke"}))

    call = run_call(
        card.card_id, dt.datetime.fromisoformat(card.aware_at), Asker(card), inventing, max_turns=4
    )
    assert any(t["kind"] == "no_advice" for t in call.agent_turns)
    assert call.extractions and all(e["status"] == "unsupported" for e in call.extractions)


def test_emergency_guard_ignores_negated_phrases():
    from voice_intake.dialogue import emergency_phrase

    assert emergency_phrase("No, nobody is in danger right now.") is None
    assert emergency_phrase("He was not unconscious, just dizzy.") is None
    assert emergency_phrase("She is unconscious and not breathing!") == "unconscious"
    assert emergency_phrase("He is not breathing") in ("not breathing", "is not breathing")


def test_guard_cases_from_review():
    from voice_intake.dialogue import emergency_phrase

    assert emergency_phrase("No, she's unconscious right now") == "unconscious"
    assert emergency_phrase("There's no time, he's unconscious") == "unconscious"
    assert emergency_phrase("No, it's still bleeding") == "still bleeding"
    assert emergency_phrase("He isn't breathing") is not None
    assert emergency_phrase("She wasn't unconscious at any point") is None


def test_readback_needs_an_explicit_yes():
    card = card_of("serious_injury")

    class Corrector(ScriptedCaller):
        def reply(self, question, fact_path, transcript):
            if question.startswith("I have the"):
                return "Actually it is a different number."
            return super().reply(question, fact_path, transcript)

    call = run_call(
        card.card_id,
        dt.datetime.fromisoformat(card.aware_at),
        Corrector(card),
        label_extractor(card),
    )
    readbacks = [t for t in call.agent_turns if t["kind"] == "readback"]
    assert readbacks and known_value(call.case, readbacks[0]["fact"]) is None


def test_extraction_schema_asks_for_booleans_and_numbers_as_strings():
    from voice_intake.dialogue import _coerce, value_schema

    assert value_schema("event.death")["properties"]["value"]["enum"] == ["yes", "no", "not stated"]
    assert value_schema("patient.age_years")["properties"]["value"]["type"] == "string"
    assert _coerce("event.death", "yes") is True
    assert _coerce("event.death", "No") is False
    assert _coerce("event.death", "not stated") is None
    assert _coerce("event.death", False) is False
    assert _coerce("patient.age_years", "72") == 72
    assert _coerce("patient.age_years", "72.5") is None
    assert _coerce("patient.age_years", "not stated") is None
    assert _coerce("patient.weight_kg", "80.5") == 80.5
