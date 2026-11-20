import datetime as dt
import itertools

import pytest

from mdrkit.case import ComplaintCase, Grounded, set_fact
from mdrkit.risk_table import load_table
from mdrkit.rules import RULES, EnterpriseContext, deadline_for, triage

TABLE = load_table()
AWARE = dt.datetime(2026, 11, 25, 15, 0, tzinfo=dt.UTC)  # a Wednesday before Thanksgiving
HARMS = (
    "event.death",
    "event.life_threatening",
    "event.permanent_impairment",
    "event.intervention_to_prevent_impairment",
)


def make_case(product_code="LZG", status="confirmed", **facts):
    case = ComplaintCase(case_id="t", aware_at=AWARE)
    base = {p: False for p in HARMS} | {
        "event.malfunction": False,
        "event.ongoing_emergency": False,
    }
    base["device.product_code"] = product_code
    for k, v in facts.items():
        base[k.replace("__", ".")] = v
    for path, value in base.items():
        if value is not None:
            case = set_fact(case, path, Grounded(value=value, status=status, source="human"))
    return case


NO_REMEDIAL = EnterpriseContext(remedial_action_recorded=False)


def test_death_is_thirty_day_with_cited_paragraphs_and_deadline():
    t = triage(make_case(event__death=True), TABLE, NO_REMEDIAL)
    assert t.category == "thirty_day"
    assert [h.rule_id for h in t.rule_path] == ["R1", "R5"]
    assert "803.50(a)(1)" in t.rule_path[0].citation
    assert t.deadline_utc == dt.datetime(2026, 12, 25, 23, 59, 59, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    "path,rule",
    [
        ("event__life_threatening", "R2a"),
        ("event__permanent_impairment", "R2b"),
        ("event__intervention_to_prevent_impairment", "R2c"),
    ],
)
def test_each_serious_injury_criterion(path, rule):
    t = triage(make_case(**{path: True}), TABLE, NO_REMEDIAL)
    assert t.category == "thirty_day" and t.rule_path[0].rule_id == rule
    assert "803.3(w)" in t.rule_path[0].citation


def test_malfunction_reportability_comes_from_the_risk_table():
    likely = triage(make_case("LZG", event__malfunction=True), TABLE, NO_REMEDIAL)
    assert likely.category == "thirty_day" and likely.rule_path[0].rule_id == "R3"
    assert "803.50(a)(2)" in likely.rule_path[0].citation
    not_likely = triage(make_case("FLL", event__malfunction=True), TABLE, NO_REMEDIAL)
    assert not_likely.category == "not_reportable"
    unknown = triage(make_case("FNL", event__malfunction=True), TABLE, NO_REMEDIAL)
    assert unknown.category == "needs_human" and unknown.rule_path[0].rule_id == "H2"
    unlisted = triage(make_case("XXX", event__malfunction=True), TABLE, NO_REMEDIAL)
    assert unlisted.category == "needs_human"


def test_five_day_triggers_and_work_day_deadline():
    t = triage(
        make_case(event__death=True), TABLE, EnterpriseContext(remedial_action_recorded=True)
    )
    assert t.category == "five_day_review" and t.rule_path[-1].rule_id == "R4a"
    assert "803.53(a)" in t.rule_path[-1].citation
    # Thanksgiving (Thu 26 Nov 2026) is skipped: Fri 27, Mon 30, Tue 1, Wed 2, Thu 3 Dec.
    assert t.deadline_utc.date() == dt.date(2026, 12, 3)
    req = triage(
        make_case(event__death=True),
        TABLE,
        EnterpriseContext(remedial_action_recorded=False, fda_written_request=True),
    )
    assert req.category == "five_day_review" and req.rule_path[-1].rule_id == "R4b"


def test_unknown_remedial_status_goes_to_a_human_with_the_strict_deadline():
    t = triage(make_case(event__death=True), TABLE, EnterpriseContext())
    assert t.category == "needs_human" and t.engine_category == "thirty_day"
    assert t.rule_path[-1].rule_id == "H5"
    assert t.deadline_utc.date() == dt.date(2026, 12, 3)


def test_not_reportable_only_when_every_decision_fact_is_known():
    t = triage(make_case(), TABLE, NO_REMEDIAL)
    assert t.category == "not_reportable" and t.rule_path[-1].rule_id == "R6"
    assert t.deadline_utc is None
    missing = triage(make_case(event__permanent_impairment=None), TABLE, NO_REMEDIAL)
    assert missing.category == "needs_human"
    assert missing.missing_facts == ["event.permanent_impairment"]


def test_unsupported_facts_are_ignored_even_when_a_value_is_present():
    case = make_case(status="unsupported", event__death=True)
    t = triage(case, TABLE, NO_REMEDIAL)
    assert t.category == "needs_human"
    assert set(t.missing_facts) == {*HARMS, "event.malfunction"}


def test_emergency_and_llm_disagreement_and_conflicts():
    em = triage(make_case(event__ongoing_emergency=True, event__death=False), TABLE)
    assert em.category == "emergency_now" and em.rule_path[0].rule_id == "R0"
    dis = triage(make_case(), TABLE, NO_REMEDIAL, llm_category="thirty_day")
    assert dis.category == "needs_human" and dis.engine_category == "not_reportable"
    assert dis.rule_path[-1].rule_id == "H4"
    same = triage(make_case(), TABLE, NO_REMEDIAL, llm_category="not_reportable")
    assert same.category == "not_reportable"
    future = make_case(event__event_date=dt.date(2026, 12, 20))
    assert triage(future, TABLE, NO_REMEDIAL).category == "needs_human"


def test_uncertainty_never_resolves_to_not_reportable():
    """Every combination of known/unknown decision facts with no positive finding."""
    paths = [*HARMS, "event.malfunction"]
    for unknown in itertools.chain.from_iterable(
        itertools.combinations(paths, r) for r in range(1, len(paths) + 1)
    ):
        for code in ("LZG", "FLL", "FNL"):
            facts = {p.replace(".", "__"): None for p in unknown}
            t = triage(make_case(code, **facts), TABLE, NO_REMEDIAL)
            assert t.category != "not_reportable", (unknown, code)


def test_every_rule_cites_its_basis_and_deadline_helper():
    assert all(r.citation for r in RULES)
    reportable = [r for r in RULES if r.outcome in {"reportable", "thirty_day", "five_day_review"}]
    assert all("21 CFR 803" in r.citation for r in reportable)
    assert deadline_for("not_reportable", AWARE) is None
