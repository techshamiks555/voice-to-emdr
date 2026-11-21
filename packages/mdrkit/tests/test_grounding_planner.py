import datetime as dt

from mdrkit.case import ComplaintCase, Evidence, Grounded, fact_specs, get_fact, set_fact
from mdrkit.grounding import date_mentions, report, spoken_identifier, verify_case
from mdrkit.planner import TEMPLATES, PlannerState, next_step, record_step
from mdrkit.transcript import Transcript, Utterance, Word


def utt(uid, speaker, text, start=0):
    words, t = [], start
    for tok in text.split():
        words.append(Word(text=tok, start_ms=t, end_ms=t + 300))
        t += 350
    return Utterance(
        utterance_id=uid, speaker=speaker, start_ms=start, end_ms=t, text=text, words=words
    )


TR = Transcript(
    call_id="c1",
    utterances=[
        utt("u1", "agent", "What is the lot number on the packaging?"),
        utt("u2", "caller", "The lot number is four seven two alpha, I think.", 5000),
        utt("u3", "caller", "It happened on March 3rd, 2026 in the evening.", 9000),
        utt("u4", "caller", "No, nobody died.", 14000),
    ],
)
AWARE = dt.datetime(2026, 3, 5, tzinfo=dt.UTC)


def with_fact(path, value, ev):
    case = ComplaintCase(case_id="c1", aware_at=AWARE)
    return set_fact(case, path, Grounded(value=value, evidence=ev))


def ev(uid, quote, start, end):
    return [Evidence(utterance_id=uid, start_ms=start, end_ms=end, quote=quote)]


def test_spoken_identifiers_and_dates_normalise():
    assert spoken_identifier("four seven two alpha") == "472A"
    assert spoken_identifier("LOT-472 A") == "LOT472A"
    assert dt.date(2026, 3, 3) in date_mentions("March 3rd, 2026", 2026)
    assert dt.date(2026, 3, 3) in date_mentions("on 3/3/26", 2026)
    assert dt.date(2026, 3, 3) in date_mentions("the 3rd of March", 2026)


def test_verbatim_quote_with_matching_times_is_grounded():
    # "four seven two alpha" are words 5-8 of u2: start 5000 + 4*350, end 5000 + 7*350 + 300.
    case = with_fact("device.lot_number", "472A", ev("u2", "four seven two alpha", 6400, 7750))
    out = verify_case(case, TR)
    g = get_fact(out, "device.lot_number")
    assert g.status == "grounded" and g.value == "472A"


def test_failures_are_unsupported_and_cleared():
    cases = {
        "not verbatim": ev("u2", "four seven three alpha", 6400, 7750),
        "bad timing": ev("u2", "four seven two alpha", 1000, 7750),
        "agent turn": ev("u1", "lot number", 1050, 1700),
        "no such utterance": ev("u9", "four", 0, 10),
    }
    for reason, evidence in cases.items():
        out = verify_case(with_fact("device.lot_number", "472A", evidence), TR)
        g = get_fact(out, "device.lot_number")
        assert g.status == "unsupported" and g.value is None, reason
        assert g.note.startswith("rejected AI value")


def test_identifier_value_must_be_readable_from_the_quote():
    case = with_fact("device.lot_number", "999Z", ev("u2", "four seven two alpha", 6400, 7750))
    g = get_fact(verify_case(case, TR), "device.lot_number")
    assert g.status == "unsupported" and "cannot be read" in g.note


def test_dates_and_booleans():
    good = with_fact(
        "event.event_date",
        dt.date(2026, 3, 3),
        ev("u3", "March 3rd, 2026", 9000 + 3 * 350, 9000 + 5 * 350 + 300),
    )
    assert get_fact(verify_case(good, TR), "event.event_date").status == "grounded"
    wrong = with_fact(
        "event.event_date",
        dt.date(2026, 3, 4),
        ev("u3", "March 3rd, 2026", 9000 + 3 * 350, 9000 + 5 * 350 + 300),
    )
    assert get_fact(verify_case(wrong, TR), "event.event_date").status == "unsupported"
    death = with_fact(
        "event.death", False, ev("u4", "No, nobody died", 14000, 14000 + 2 * 350 + 300)
    )
    out = verify_case(death, TR)
    assert get_fact(out, "event.death").status == "grounded"
    rep = report(death, out)
    assert (rep.proposed, rep.grounded, rep.unsupported) == (1, 1, 0)
    flipped = with_fact(
        "event.death", True, ev("u4", "No, nobody died", 14000, 14000 + 2 * 350 + 300)
    )
    g = get_fact(verify_case(flipped, TR), "event.death")
    assert g.status == "unsupported" and "cannot be read" in g.note


def test_human_confirmed_facts_are_not_touched():
    case = ComplaintCase(case_id="c1", aware_at=AWARE)
    case = set_fact(case, "event.death", Grounded(value=True, source="human", status="confirmed"))
    assert get_fact(verify_case(case, TR), "event.death").status == "confirmed"


def test_every_question_has_a_template():
    for spec in fact_specs().values():
        if spec.question:
            assert spec.question in TEMPLATES, spec.path


def test_planner_order_readback_escalation_and_close():
    case = ComplaintCase(case_id="c", aware_at=AWARE)
    state = PlannerState()
    step = next_step(case, state)
    assert step.kind == "ask" and step.fact_path == "event.ongoing_emergency"
    assert step.critical and not step.llm_may_rephrase
    assert step.text == TEMPLATES["ongoing_emergency"]

    em = set_fact(case, "event.ongoing_emergency", Grounded(value=True, status="grounded"))
    assert next_step(em, PlannerState()).kind == "escalate"

    dead = set_fact(case, "event.ongoing_emergency", Grounded(value=False, status="grounded"))
    dead = set_fact(dead, "event.death", Grounded(value=True, status="grounded"))
    nxt = next_step(dead, PlannerState())
    assert nxt.fact_path == "event.malfunction"  # serious-injury detail skipped after a death

    lot = set_fact(dead, "device.lot_number", Grounded(value="L123", status="grounded"))
    st = PlannerState()
    rb = next_step(lot, st)
    assert rb.kind == "readback" and "L123" in rb.text
    record_step(st, rb)
    assert next_step(lot, st).kind == "ask"

    st2 = PlannerState()
    for _ in range(60):
        s = next_step(case, st2)
        record_step(st2, s)
        if s.kind == "close":
            break
    assert s.kind == "close"
    assert max(st2.asked.values()) <= 2
