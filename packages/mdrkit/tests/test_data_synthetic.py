import datetime as dt
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from mdrkit import datasets
from mdrkit.case import ComplaintCase, apply_extraction, extraction_schema, fact_specs, get_fact
from mdrkit.grounding import verify_case
from mdrkit.ontology import OntologyPinError, load_release, pack_hash
from mdrkit.pii import residual_hits, scrub
from mdrkit.risk_table import build_table, derive_risk, load_table
from mdrkit.synthetic import generate_cards, simulate_call
from mdrkit.workdays import add_work_days, federal_holidays

TABLE = load_table()


def test_2026_holidays_match_the_opm_schedule():
    # OPM 2026 schedule, opened 2026-11-20 (Independence Day observed Friday 3 July).
    expected = {
        dt.date(2026, m, d)
        for m, d in [
            (1, 1),
            (1, 19),
            (2, 16),
            (5, 25),
            (6, 19),
            (7, 3),
            (9, 7),
            (10, 12),
            (11, 11),
            (11, 26),
            (12, 25),
        ]
    }
    assert federal_holidays(2026) == expected
    # New Year's Day 2028 falls on a Saturday and is observed on Friday 31 December 2027.
    assert dt.date(2027, 12, 31) in federal_holidays(2027)
    assert add_work_days(dt.date(2026, 7, 2), 1) == dt.date(2026, 7, 6)


def test_pii_scrub_patterns_and_residuals():
    text = (
        "Pt called from 555-123-4567, email a.b@example.com, SSN 123-45-6789, "
        "DOB: 01/02/1950, lives at 12 Oak Tree Lane. Dr. Jane Smith noted MRN 77812. "
        "The 93 year old patient. Lot 4721 and (b)(6) kept."
    )
    res = scrub(text)
    for label in ("PHONE", "EMAIL", "SSN", "DOB", "ADDRESS", "NAME", "MRN", "AGE"):
        assert res.replaced.get(label, 0) >= 1, label
    assert residual_hits(res.text) == {}
    assert "Lot 4721" in res.text and "(b)(6)" in res.text


def test_gmdn_fields_are_stripped_at_any_depth():
    rec = {
        "device": [
            {
                "brand_name": "X",
                "gmdn_terms": [{"code": "1", "name": "n"}],
                "openfda": {"gmdnPTName": "y", "device_class": "2"},
            }
        ]
    }
    counter: Counter[str] = Counter()
    out = datasets.strip_gmdn(rec, counter)
    assert "gmdn" not in json.dumps(out).lower()
    assert counter["gmdn_fields_removed"] == 2
    assert out["device"][0]["openfda"]["device_class"] == "2"


def test_download_pins_and_refuses_silent_upstream_changes(tmp_path: Path):
    src_file = tmp_path / "upstream.txt"
    src_file.write_text("v1")
    src = datasets.Source(
        name="t",
        title="t",
        url=src_file.as_uri(),
        filename="t.txt",
        licence="CC0",
        licence_url="u",
        page_url="u",
        process="none",
    )
    pins: dict = {}
    pin = datasets.download(src, tmp_path / "raw", pins, repin=False)
    assert pin["sha256"] == hashlib.sha256(b"v1").hexdigest() and pin["bytes"] == 2
    pins["t"] = pin
    (tmp_path / "raw" / "t.txt").write_text("v2")
    with pytest.raises(RuntimeError, match="upstream changed"):
        datasets.download(src, tmp_path / "raw", pins, repin=False)
    assert datasets.download(src, tmp_path / "raw", pins, repin=True)["bytes"] == 2


def test_slim_event_scrubs_narratives():
    counts: Counter[str] = Counter()
    rec = {
        "report_number": "1",
        "mdr_text": [{"text": "call 555-111-2222", "text_type_code": "D"}],
        "device": [{"device_report_product_code": "LZG", "openfda": {"device_class": "2"}}],
    }
    slim = datasets.slim_event(rec, counts)
    assert slim["mdr_text"][0]["text"] == "call [PHONE]"
    assert slim["devices"][0]["product_code"] == "LZG" and counts["pii_PHONE"] == 1


def test_risk_table_derivation_and_build():
    assert derive_risk(False, True)[0] == "likely"
    assert derive_risk(True, False)[0] == "unknown"
    rows = [
        {
            "PRODUCTCODE": "AAA",
            "DEVICENAME": "Thing",
            "DEVICECLASS": "2",
            "Implant_Flag": "N",
            "Life_Sustain_support_flag": "Y",
        }
    ]
    t = build_table(rows, {}, ["AAA"], "fixture")
    assert t["entries"]["AAA"]["malfunction_risk"] == "likely"
    with pytest.raises(KeyError):
        build_table(rows, {}, ["ZZZ"], "fixture")
    assert TABLE.risk("LZG") == "likely" and TABLE.risk("FNL") == "unknown"
    assert TABLE.risk(None) == "unknown"


def test_extraction_schema_matches_case_model():
    schema = extraction_schema()
    assert set(schema["properties"]) == set(fact_specs())
    case = ComplaintCase(case_id="x", aware_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
    out = apply_extraction(case, {"device.lot_number": {"value": "L1", "evidence": []}})
    g = get_fact(out, "device.lot_number")
    assert g.value == "L1" and g.status == "unsupported" and g.source == "ai"


def test_synthetic_cards_are_seeded_labelled_and_cover_every_category():
    a = generate_cards(120, 7, TABLE)
    b = generate_cards(120, 7, TABLE)
    assert [c.as_dict() for c in a] == [c.as_dict() for c in b]
    assert all(c.synthetic for c in a)
    cats = Counter(c.expected_category for c in a)
    assert set(cats) == {
        "emergency_now",
        "five_day_review",
        "thirty_day",
        "not_reportable",
        "needs_human",
    }


def test_simulated_call_gold_evidence_passes_the_grounding_verifier():
    for card in generate_cards(30, 11, TABLE):
        call = simulate_call(card)
        assert call.transcript.synthetic
        starts = [u.start_ms for u in call.transcript.utterances]
        assert starts == sorted(starts)
        case = ComplaintCase(
            case_id=card.card_id, aware_at=dt.datetime.fromisoformat(card.aware_at)
        )
        case = apply_extraction(case, call.gold)
        out = verify_case(case, call.transcript)
        for path in call.gold:
            assert get_fact(out, path).status == "grounded", (card.card_id, path)
        if card.kind == "emergency":
            assert call.agent_steps[-1].startswith("escalate")


def test_ontology_pack_pin_check(tmp_path: Path):
    pack = tmp_path / "pack.json"
    pack.write_text(
        json.dumps(
            {
                "version": "0.1.0",
                "concepts": {
                    "A01": {"annex": "A", "broader": []},
                    "A0101": {"annex": "A", "broader": ["A01"]},
                    "A0102": {
                        "annex": "A",
                        "broader": ["A01"],
                        "deprecated": True,
                        "replaced_by": "A0101",
                    },
                },
            }
        )
    )
    rel = load_release(pack, {"version": "0.1.0", "pack_sha256": pack_hash(pack)})
    assert rel.is_valid("A0101") and not rel.is_valid("A0102") and rel.exists("A0102")
    assert rel.resolve("A0102") == "A0101" and rel.ancestors("A0101") == ["A01"]
    with pytest.raises(OntologyPinError):
        load_release(pack, {"version": "0.1.0", "pack_sha256": "sha256:" + "0" * 64})
