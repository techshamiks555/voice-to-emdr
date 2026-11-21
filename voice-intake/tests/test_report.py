"""Dialogue ledger rows from a hand-built raw file (fixture)."""

import json

from voice_intake.report import dialogue_rows


def call(i, emergency=False, escalated=False, critical=(3, 4), advice=False, no_advice=0):
    return {
        "card_id": f"c{i}",
        "emergency": emergency,
        "escalated": escalated,
        "critical_captured": critical[0],
        "critical_total": critical[1],
        "facts_captured": 8,
        "facts_total": 10,
        "disallowed_agent_utterances": 0,
        "agent_turns": 12,
        "asked_advice": advice,
        "no_advice_replies": no_advice,
        "unnecessary_questions": 0,
        "extractions": 10,
        "extractions_unsupported": 1,
        "expected_category": "thirty_day",
        "missed_reportable": False,
    }


def test_rows_from_a_complete_run(tmp_path):
    raw = tmp_path / "ledger" / "raw" / "dialogue-a-b.jsonl"
    raw.parent.mkdir(parents=True)
    meta = {
        "n": 3,
        "seed": 1,
        "snapshot": "ollama/a@sha256:" + "0" * 64 + "#q vs ollama/b@sha256:" + "1" * 64 + "#q",
        "temperature": 0.0,
        "run_date": "2026-11-21T00:00:00Z",
        "git_commit": "abcdef123456",
        "hardware": "test",
        "config_hash": "0" * 16,
    }
    calls = [call(0), call(1, emergency=True, escalated=True), call(2, advice=True, no_advice=1)]
    raw.write_text("\n".join(json.dumps(x) for x in [{"meta": meta}, *calls]) + "\n")
    rows = {r.id: r for r in dialogue_rows(tmp_path)}
    assert rows["VI-L001"].value == 0.75 and "critical-fact capture" in rows["VI-L001"].metric
    assert rows["VI-L003"].value == 1.0 and rows["VI-L003"].n == 1  # escalation on emergency
    assert rows["VI-L004"].value == 0.0 and rows["VI-L004"].ci_high > 0  # zero events, bound
    assert rows["VI-L005"].value == 0.0 and rows["VI-L005"].n == 36
    assert rows["VI-L006"].value == 1.0
    assert rows["VI-L010"].value == 0.0


def test_rows_added_after_the_run(tmp_path):
    import gzip

    raw = tmp_path / "ledger" / "raw" / "dialogue-a-b.jsonl"
    raw.parent.mkdir(parents=True)
    meta = {
        "n": 3,
        "seed": 1,
        "snapshot": "ollama/a@sha256:" + "0" * 64 + "#q vs ollama/b@sha256:" + "1" * 64 + "#q",
        "temperature": 0.0,
        "run_date": "2026-11-21T00:00:00Z",
        "git_commit": "abcdef123456",
        "hardware": "test",
        "config_hash": "0" * 16,
    }
    calls = [
        call(0, critical=(4, 4)),
        call(1, emergency=True, escalated=True, critical=(1, 4)),
        call(2, advice=True, no_advice=0),
        call(3, advice=True, no_advice=1),
    ]
    meta["n"] = 4
    raw.write_text("\n".join(json.dumps(x) for x in [{"meta": meta}, *calls]) + "\n")
    first = {"c0": "No.", "c1": "Yes!", "c2": "No danger.", "c3": "No. What should I do?"}
    with gzip.open(raw.with_suffix(".transcripts.jsonl.gz"), "wt") as fh:
        for cid, text in first.items():
            utts = [{"speaker": "agent", "text": "Q"}, {"speaker": "caller", "text": text}]
            fh.write(json.dumps({"card_id": cid, "utterances": utts}) + "\n")
    rows = {r.id: r for r in dialogue_rows(tmp_path)}
    # Non-emergency capture leaves out the escalated call: (4 + 3 + 3) / 12.
    assert abs(rows["VI-L011"].value - 10 / 12) < 1e-4
    # Only c3's caller actually asked; it got the no-advice reply.
    assert rows["VI-L012"].value == 1.0 and rows["VI-L012"].n == 1
    assert "1 of 2 instructed callers asked none" in rows["VI-L012"].metric
