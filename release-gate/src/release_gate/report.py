"""Ledger rows: gate validation (RG-L001 on) and the canary demo (RG-L050 on)."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from loopkit.ledger import LedgerRow
from loopkit.stats import clopper_pearson, zero_count_upper_bound


def _read(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return lines[0]["meta"], lines[1:]


def _share(k: int, n: int) -> tuple[float, float, str]:
    if k == 0:
        return 0.0, zero_count_upper_bound(n).high, "exact upper bound, zero events"
    if k == n:
        return 1.0 - zero_count_upper_bound(n).high, 1.0, "exact lower bound, no misses"
    cp = clopper_pearson(k, n)
    return cp.low, cp.high, cp.method


def validation_rows(root: Path) -> list[LedgerRow]:
    raw = root / "ledger" / "raw" / "validation.jsonl"
    if not raw.exists():
        return []
    meta, trials = _read(raw)
    groups: dict[tuple[str, bool, float], list[dict[str, Any]]] = defaultdict(list)
    for t in trials:
        size = t["size"] if t["kind"] == "drop" else 0.0
        groups[(t["kind"], t["planted"], size)].append(t)
    order = sorted(groups, key=lambda g: (not g[1], g[0], g[2]))
    # Fixed ids per kind, so a new kind of trial never renumbers published rows.
    ids = {
        ("drop", True, 0.01): 1,
        ("drop", True, 0.02): 2,
        ("drop", True, 0.05): 3,
        ("missing_metadata", True, 0.0): 4,
        ("slo_breach", True, 0.0): 5,
        ("zero_tolerance_miss", True, 0.0): 6,
        ("identical", False, 0.0): 7,
        ("reordered", False, 0.0): 8,
        ("symmetric_noise", False, 0.0): 9,
    }
    rows = []
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id="n/a (deterministic code)",
        temperature=None,
        seed=20261121,
        config_hash=meta["config_hash"],
        hardware=meta["hardware"],
        raw_file=str(raw.relative_to(root)),
        git_commit=meta["git_commit"],
    )
    for kind, planted, size in order:
        i = ids.get((kind, planted, size))
        if i is None:
            continue
        ts = groups[(kind, planted, size)]
        k = sum(t["blocked"] for t in ts)
        lo, hi, method = _share(k, len(ts))
        what = (
            f"planted {kind.replace('_', ' ')}"
            + (f" of {size:.0%} net (624 items)" if kind == "drop" else "")
            + ": caught out of planted"
            if planted
            else f"clean change ({kind.replace('_', ' ')}): false blocks out of clean"
        )
        rows.append(
            LedgerRow(
                id=f"RG-L{i:03d}",
                metric=f"gate validation, {what} ({k} of {len(ts)})",
                value=round(k / len(ts), 4),
                ci_low=round(lo, 4),
                ci_high=round(hi, 4),
                ci_method=method,
                n=len(ts),
                raw_row=f'"kind": "{kind}"',
                **common,
            )
        )
    return rows


def canary_rows(root: Path) -> list[LedgerRow]:
    raw = root / "ledger" / "raw" / "canary.jsonl"
    if not raw.exists():
        return []
    meta, recs = _read(raw)
    rows = []
    nid = 50
    for run in recs:
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id="n/a (stub endpoints, no model)",
            temperature=None,
            seed=run["seed"],
            config_hash=meta["config_hash"],
            hardware=meta["hardware"],
            raw_file=str(raw.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        cand = [r for r in run["requests"] if r["arm"] == "candidate"]
        bad = sum(not r["ok"] for r in cand)
        lo, hi, method = _share(bad, len(cand)) if cand else (0.0, 1.0, "none")
        rows.append(
            LedgerRow(
                id=f"RG-L{nid:03d}",
                metric=f"canary {run['name']}: candidate failure share before the decision "
                f"({bad} of {len(cand)}; outcome {run['outcome']})",
                value=round(bad / len(cand), 4) if cand else 0.0,
                ci_low=round(lo, 4),
                ci_high=round(hi, 4),
                ci_method=method,
                n=len(cand),
                raw_row=f'"name": "{run["name"]}"',
                **common,
            )
        )
        nid += 1
    return rows


def all_rows(root: Path) -> list[LedgerRow]:
    return validation_rows(root) + canary_rows(root)
