import datetime as dt

import pytest

from mdrkit.case import CodeProposal
from mdrkit.emdr import NotExportable, SignatureInfo, build, validate
from mdrkit.risk_table import load_table
from mdrkit.rules import EnterpriseContext, triage
from mdrkit.synthetic import generate_cards, truth_case

SHA = "a" * 64


def reportable_case():
    table = load_table()
    card = next(c for c in generate_cards(40, 3, table) if c.expected_category == "thirty_day")
    case = truth_case(card)
    case = case.model_copy(
        update={
            "triage": triage(case, table, EnterpriseContext(remedial_action_recorded=False)),
            "codes": [CodeProposal(code="A140801", annex="A", confidence=0.9, status="confirmed")],
        }
    )
    return case


def sig(sha=SHA, meaning="approval"):
    return SignatureInfo(
        "Scripted Reviewer (fixture)", meaning, dt.datetime(2026, 11, 21, tzinfo=dt.UTC), sha
    )


def test_signed_reportable_case_builds_valid_subset_xml():
    case = reportable_case()
    xml = build(case, version=3, content_sha256=SHA, signatures=[sig()])
    res = validate(xml)
    assert res.ok, res.errors
    text = xml.decode()
    assert 'synthetic="true"' in text and "thirty_day" in text and "A140801" in text
    assert 'item="D4"' in text  # lot, serial and model numbers carry their 3500A item


def test_build_fails_closed_without_a_matching_approval():
    case = reportable_case()
    with pytest.raises(NotExportable):
        build(case, version=3, content_sha256=SHA, signatures=[])
    with pytest.raises(NotExportable):
        build(case, version=3, content_sha256=SHA, signatures=[sig(meaning="review")])
    with pytest.raises(NotExportable):
        build(case, version=3, content_sha256=SHA, signatures=[sig(sha="b" * 64)])


def test_non_reportable_triage_cannot_be_exported():
    case = reportable_case()
    case = case.model_copy(
        update={"triage": case.triage.model_copy(update={"category": "not_reportable"})}
    )
    with pytest.raises(NotExportable):
        build(case, version=1, content_sha256=SHA, signatures=[sig()])


def test_validator_rejects_malformed_and_incomplete_documents():
    assert not validate(b"<not-xml").ok
    bad = (
        b'<emdrSubset xmlns="urn:v2e:emdr-subset:0.1" synthetic="true" schemaVersion="0.1">'
        b"<report/></emdrSubset>"
    )
    assert not validate(bad).ok
