import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from loopkit.claims import check_lines, check_repository, numbers_in
from loopkit.ledger import LedgerRow, check_raw_files, read_ledger, upsert_rows

SNAP = (
    "ollama/qwen3:8b@sha256:500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41#Q4_K_M"
)


def row(**kw):
    base = dict(
        id="OS-L001",
        metric="recall@5",
        value=0.82,
        ci_low=0.74,
        ci_high=0.89,
        ci_method="paired percentile bootstrap",
        n=120,
        run_date="2026-11-20T21:00:00Z",
        model_snapshot_id=SNAP,
        temperature=0.0,
        seed=7,
        config_hash="abcdef1234",
        hardware="test cpu",
        raw_file="ledger/raw/run.jsonl",
        raw_row=2,
        git_commit="a3f2df0",
    )
    base.update(kw)
    return LedgerRow(**base)


def test_valid_row_and_rejections():
    assert row().id == "OS-L001"
    with pytest.raises(ValidationError, match="not pinned"):
        row(model_snapshot_id="ollama/qwen3:8b")
    with pytest.raises(ValidationError, match="outside its interval"):
        row(value=0.95)
    with pytest.raises(ValidationError, match="UTC"):
        row(run_date="2026-11-20T21:00:00+05:30")
    with pytest.raises(ValidationError, match="committed tree"):
        row(git_commit="a3f2df0+dirty")
    assert row(model_snapshot_id="n/a (deterministic code)").model_snapshot_id.startswith("n/a")


def test_upsert_is_idempotent_and_raw_files_are_checked(tmp_path: Path):
    raw = tmp_path / "ledger" / "raw" / "run.jsonl"
    raw.parent.mkdir(parents=True)
    raw.write_text('{"a": 1}\n{"b": 2}\n')
    path = tmp_path / "ledger" / "ledger.jsonl"
    upsert_rows(path, [row(), row(id="OS-L002", raw_row='"b"')])
    first = path.read_bytes()
    upsert_rows(path, [row()])
    assert path.read_bytes() == first
    rows = read_ledger(path)
    assert [r.id for r in rows] == ["OS-L001", "OS-L002"]
    assert check_raw_files(tmp_path, rows) == []
    bad = check_raw_files(tmp_path, [row(raw_row=9), row(raw_file="missing.jsonl")])
    assert len(bad) == 2


@pytest.mark.parametrize(
    "line",
    [
        "Triage cites 21 CFR 803.50(a)(2) and 803.53(a) for 5-day reports.",
        "Aligned with ISO/IEC 42001:2023, self-assessed; see Annex A and A.6.2.",
        "Runs on Python 3.12 with qwen3:8b and llama3.2:3b on Form 3500A records.",
        "Opened 2026-11-20; arXiv 2406.12045; tag ontology-studio/v0.1.0; recall@5 metric.",
        "Records are modeled on 21 CFR 11.10(e), 11.50 and 11.70 (Part 11-style).",
        "1. Build the release.",
    ],
)
def test_identifiers_are_not_numbers(line):
    assert numbers_in(line) == []


def test_lines_with_numbers_need_matching_ledger_rows():
    ledger = {
        "OS-L001": row(),
        "OS-L002": row(id="OS-L002", value=1.0, ci_low=None, ci_high=None, n=12, ci_method="count"),
    }
    ok = [
        (1, "GraphRAG recall@5 0.82 [0.74, 0.89] on 120 questions (OS-L001)."),
        (2, "Recall@5 reached 82% (OS-L001)."),
        (3, "All 12 of 12 seeded invalid changes were rejected (OS-L002)."),
    ]
    assert check_lines("README.md", ok, ledger) == []
    bad = check_lines("README.md", [(4, "Recall@5 reached 0.91 (OS-L001).")], ledger)
    assert bad and "does not match" in bad[0].reason
    bare = check_lines("README.md", [(5, "Latency p95 was 120 ms.")], ledger)
    assert bare and "without a ledger id" in bare[0].reason
    unknown = check_lines("README.md", [(6, "See OS-L099.")], ledger)
    assert unknown and "not found" in unknown[0].reason


def test_repository_scan_skips_code_and_checks_project_json(tmp_path: Path):
    (tmp_path / "README.md").write_text("Intro.\n```bash\nmake test  # 42 seconds\n```\n")
    mod = tmp_path / "ontology-studio"
    (mod / "docs").mkdir(parents=True)
    (mod / "README.md").write_text("No measured result yet.\n")
    (mod / "project.json").write_text(
        json.dumps({"claim": "Recall 0.5 (OS-L001)", "ledger_ids": []})
    )
    problems = check_repository(tmp_path)
    reasons = sorted(p.reason for p in problems)
    assert any("ledger id OS-L001 not found" in r for r in reasons)
    assert any("ledger_ids does not list" in r for r in reasons)
    assert not any(p.path == "README.md" for p in problems)
