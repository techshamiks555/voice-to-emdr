"""Evidence ledger: one row per published number, with its provenance.

Each module keeps ``ledger/ledger.jsonl``. A row records where the number came from
(raw file and row), when and with what (run date, model snapshot, temperature, seed,
config hash, hardware, git commit), and its interval.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LEDGER_ID = re.compile(r"\b(OS|FE|AH|ES|VI|RG|VE|GV)-L(\d{3,})\b")
PREFIX_BY_MODULE = {
    "ontology-studio": "OS",
    "finetune-eval": "FE",
    "agent-harness": "AH",
    "enterprise-sandbox": "ES",
    "voice-intake": "VI",
    "release-gate": "RG",
    "product": "VE",
}
LEDGER_PATH = Path("ledger") / "ledger.jsonl"
# A snapshot that is not a model run must say so explicitly; anything else must carry a
# content digest or an immutable revision so that no number comes from a moving alias.
NO_MODEL = "n/a (deterministic code)"
_PINNED = re.compile(r"(sha256:[0-9a-f]{12,}|@[0-9a-f]{12,}|rev:[0-9a-f]{12,})")


class LedgerRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^(OS|FE|AH|ES|VI|RG|VE|GV)-L\d{3,}$")
    metric: str = Field(min_length=3)
    value: float
    ci_low: float | None
    ci_high: float | None
    ci_method: str
    n: int = Field(ge=0)
    run_date: str
    model_snapshot_id: str
    temperature: float | None
    seed: int | None
    config_hash: str = Field(min_length=8)
    hardware: str = Field(min_length=3)
    raw_file: str
    raw_row: str | int
    git_commit: str = Field(pattern=r"^[0-9a-f]{7,40}(\+dirty)?$")
    unit: str = ""
    notes: str = ""

    @field_validator("run_date")
    @classmethod
    def _utc(cls, v: str) -> str:
        if not v.endswith("Z"):
            raise ValueError("run_date must be UTC ISO 8601 ending in Z")
        datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v

    @field_validator("model_snapshot_id")
    @classmethod
    def _pinned(cls, v: str) -> str:
        if v.startswith("n/a"):
            return v
        if not all(_PINNED.search(part) for part in re.split(r"\s(?:vs|\+)\s", v)):
            raise ValueError(f"model snapshot {v!r} is not pinned to a digest or revision")
        return v

    @model_validator(mode="after")
    def _interval(self) -> LedgerRow:
        if (self.ci_low is None) != (self.ci_high is None):
            raise ValueError("ci_low and ci_high must both be set or both be null")
        if self.ci_low is not None and self.ci_high is not None:
            tol = 1e-9 * max(1.0, abs(self.value))
            if not self.ci_low - tol <= self.value <= self.ci_high + tol:
                raise ValueError("value lies outside its interval")
        if self.git_commit.endswith("+dirty"):
            raise ValueError("ledger rows must come from a committed tree")
        return self


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_ledger(path: Path) -> list[LedgerRow]:
    if not path.exists():
        return []
    rows = []
    for no, line in enumerate(path.read_text().splitlines(), 1):
        if line.strip():
            try:
                rows.append(LedgerRow.model_validate_json(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{no}: {exc}") from exc
    return rows


def write_ledger(path: Path, rows: Iterable[LedgerRow]) -> None:
    rows = sorted(rows, key=lambda r: (r.id[:2], int(LEDGER_ID.match(r.id).group(2))))  # type: ignore[union-attr]
    ids = [r.id for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate ledger ids")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r.model_dump(), sort_keys=True) + "\n" for r in rows))


def upsert_rows(path: Path, new: Iterable[LedgerRow]) -> list[LedgerRow]:
    """Replace rows with matching ids and keep the rest, so a regeneration is idempotent."""
    by_id = {r.id: r for r in read_ledger(path)}
    for r in new:
        by_id[r.id] = r
    rows = list(by_id.values())
    write_ledger(path, rows)
    return rows


def check_raw_files(module_root: Path, rows: Iterable[LedgerRow]) -> list[str]:
    """Each row's raw file must exist and contain its raw row (a line number or a key)."""
    problems = []
    for r in rows:
        raw = module_root / r.raw_file
        if not raw.exists():
            problems.append(f"{r.id}: raw file {r.raw_file} does not exist")
            continue
        if isinstance(r.raw_row, int):
            n_lines = sum(1 for _ in _open_text(raw))
            if not 1 <= r.raw_row <= n_lines:
                problems.append(f"{r.id}: raw row {r.raw_row} outside 1..{n_lines}")
        elif not any(r.raw_row in line for line in _open_text(raw)):
            problems.append(f"{r.id}: raw row key {r.raw_row!r} not found in {r.raw_file}")
    return problems


def _open_text(path: Path) -> Iterable[str]:
    if path.suffix == ".gz":
        import gzip

        with gzip.open(path, "rt") as fh:
            yield from fh
    else:
        with path.open() as fh:
            yield from fh
