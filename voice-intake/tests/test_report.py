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
