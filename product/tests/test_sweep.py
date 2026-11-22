"""Ledger rows from end-to-end sweep files: counts, intervals and which calls each row covers."""

import json

import pytest

from voice_to_emdr.sweep import _share, load_pool, sweep_rows


def item(card, expected, triage, *, unsigned=409, export=200, codes=3, total=1.0):
    return {
        "card_id": card,
        "kind": "k",
        "synthetic": True,
        "expected_category": expected,
        "triage_category": triage,
        "triage_agrees": expected == triage,
        "missed_reportable": expected != "not_reportable" and triage == "not_reportable",
        "escalated": False,
        "grounded_facts": 5,
        "codes": codes,
        "unsigned_export_status": unsigned,
        "export_status": export,
        "voice_s": 0.2,
        "suggest_s": 1.0,
        "triage_s": 0.01,
        "intake_s": 0.05,
        "sign_export_s": 0.2,
        "total_s": total,
        "model_seconds": 10.0,
        "model_calls": 40,
        "model_cached": 40,
        "input_tokens": 1000,
        "output_tokens": 100,
    }


def write_sweep(root, label, items, n):
    raw = root / "ledger" / "raw" / f"sweep-{label}.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text("".join(json.dumps(i) + "\n" for i in items))
    meta = {
        "config_hash": "abcdef0123456789",
        "snapshot": f"ollama/a:1@sha256:{'1' * 64}#Q4_K_M vs ollama/b:2@sha256:{'2' * 64}#Q4_K_M",
        "temperature": 0.0,
        "seed": 12,
        "n": n,
        "hardware": "test CPU",
        "git_commit": "deadbeef",
        "run_date": "2026-11-22T00:00:00Z",
    }
    raw.with_suffix(".meta.json").write_text(json.dumps(meta))


def by_metric(rows, start):
    return next(r for r in rows if r.metric.startswith(start))


def test_share_reports_zero_counts_with_their_exact_upper_bound():
    v, lo, hi, method = _share(0, 20)
    assert (v, lo) == (0.0, 0.0)
    assert hi == pytest.approx(1 - 0.05 ** (1 / 20))
    assert "zero events" in method


def test_share_all_successes_gives_the_mirrored_lower_bound():
    v, lo, hi, _ = _share(20, 20)
    assert (v, hi) == (1.0, 1.0)
    assert lo == pytest.approx(0.05 ** (1 / 20))


def test_share_uses_clopper_pearson_in_between():
    v, lo, hi, method = _share(3, 10)
    assert v == pytest.approx(0.3)
    assert lo == pytest.approx(0.0667, abs=1e-4)
    assert hi == pytest.approx(0.6525, abs=1e-4)
    assert method == "Clopper-Pearson exact"


def test_incomplete_sweeps_give_no_rows(tmp_path):
    write_sweep(tmp_path, "part", [item("c1", "thirty_day", "thirty_day")], n=2)
    assert sweep_rows(tmp_path) == []


def test_rows_count_the_right_calls(tmp_path):
    items = [
        item("c1", "thirty_day", "thirty_day"),
        item("c2", "five_day_review", "needs_human", export=409),
        item("c3", "not_reportable", "needs_human", export=409),
        item("c4", "emergency_now", "not_reportable", export=409, codes=0),
    ]
    write_sweep(tmp_path, "scripted-seed21", items, n=4)
    rows = sweep_rows(tmp_path)
    assert [r.id for r in rows[:3]] == ["VE-L001", "VE-L002", "VE-L003"]
    missed = by_metric(rows, "reportable calls triaged not reportable")
    assert (missed.value, missed.n) == (pytest.approx(1 / 3, abs=1e-4), 3)
    agree = by_metric(rows, "triage category agrees")
    assert (agree.value, agree.n) == (0.25, 4)
    accepted = by_metric(rows, "calls triaged 30-day or 5-day whose signed version")
    assert (accepted.value, accepted.n) == (1.0, 1)
    refused = by_metric(rows, "calls triaged not reportable or needs human whose")
    assert (refused.value, refused.n) == (1.0, 3)
    unsigned = by_metric(rows, "export refused before")
    assert unsigned.value == 1.0
    assert all(r.model_snapshot_id.startswith("ollama/a:1@sha256") for r in rows)
    assert all("(scripted-seed21, 4 synthetic calls)" in r.metric for r in rows)


def test_load_pool_reads_cards_and_advice_flags(tmp_path):
    raw = tmp_path / "dialogue.jsonl"
    lines = [
        {"meta": {"n": 2, "seed": 12, "snapshot": "s"}},
        {"card_id": "card-12-0000", "kind": "death", "asked_advice": 1, "expected_category": "x"},
        {"card_id": "card-12-0001", "kind": "benign", "asked_advice": 0, "expected_category": "y"},
    ]
    raw.write_text("".join(json.dumps(x) + "\n" for x in lines))
    meta, cards = load_pool(raw)
    assert meta["seed"] == 12
    assert [c["asked_advice"] for c in cards] == [True, False]


def test_each_sweep_keeps_its_id_block(tmp_path):
    rows_one = [item("c1", "thirty_day", "thirty_day")]
    write_sweep(tmp_path, "dialogue-seed12", rows_one, n=1)
    first = sweep_rows(tmp_path)
    assert first[0].id == "VE-L041"
    write_sweep(tmp_path, "scripted-seed21", rows_one, n=1)
    both = sweep_rows(tmp_path)
    assert {r.id for r in first} <= {r.id for r in both}
    assert min(r.id for r in both) == "VE-L001"
