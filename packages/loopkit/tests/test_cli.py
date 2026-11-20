import json
from pathlib import Path

from loopkit.cli import main

ROW = {
    "id": "OS-L001",
    "metric": "share of seeded changes rejected",
    "value": 1.0,
    "ci_low": 0.7,
    "ci_high": 1.0,
    "ci_method": "Clopper-Pearson exact",
    "n": 10,
    "run_date": "2026-11-20T21:00:00Z",
    "model_snapshot_id": "n/a (deterministic code)",
    "temperature": None,
    "seed": 1,
    "config_hash": "0123456789",
    "hardware": "test cpu",
    "raw_file": "ledger/raw/r.jsonl",
    "raw_row": 1,
    "git_commit": "a3f2df0",
}

SCRIPT = """import json, pathlib
row = json.loads(pathlib.Path("row.json").read_text())
pathlib.Path("ledger/raw").mkdir(parents=True, exist_ok=True)
pathlib.Path("ledger/raw/r.jsonl").write_text('{"rejected": 10}\\n')
pathlib.Path("ledger/ledger.jsonl").write_text(json.dumps(row, sort_keys=True) + "\\n")
"""


def make_module(root: Path, row: dict) -> Path:
    mod = root / "ontology-studio"
    mod.mkdir(parents=True)
    (mod / "regen.py").write_text(SCRIPT)
    (mod / "row.json").write_text(json.dumps(row))
    (mod / "evals.yaml").write_text(
        "module: ontology-studio\nledger_prefix: OS\nledger_commands:\n  - python regen.py\n"
    )
    return mod


def test_ledgers_regenerate_and_validate(tmp_path: Path):
    make_module(tmp_path, ROW)
    assert main(["ledgers", "--root", str(tmp_path)]) == 0
    assert main(["ledgers", "--root", str(tmp_path), "--check"]) == 0
    assert main(["validate", "--root", str(tmp_path)]) == 0


def test_ledger_check_fails_when_regeneration_changes_rows(tmp_path: Path):
    mod = make_module(tmp_path, ROW)
    (mod / "ledger").mkdir()
    (mod / "ledger" / "ledger.jsonl").write_text("")
    assert main(["ledgers", "--root", str(tmp_path), "--check"]) == 1


def test_wrong_prefix_is_reported(tmp_path: Path):
    make_module(tmp_path, {**ROW, "id": "FE-L001"})
    assert main(["ledgers", "--root", str(tmp_path)]) == 1
