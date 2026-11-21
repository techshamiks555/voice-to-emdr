"""Ledger rows from raw trial files: pass^k per variant, paired variant differences.

IDs are stable by construction: AH-L001 to AH-L049 per variant and model, AH-L050 to
AH-L099 for paired differences, AH-L100 on for the gateway and AH-L150 on for probes.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from loopkit.ledger import LedgerRow
from loopkit.stats import (
    bootstrap_ci,
    clopper_pearson,
    latency_percentiles,
    paired_bootstrap,
    pass_hat_k_ci,
    zero_count_upper_bound,
)

SEED = 20261121
K_VALUES = (1, 2, 3)
MIN_SHARED_TASKS = 5


def read_raw(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return lines[0]["meta"], lines[1:]


def task_key(r: dict[str, Any]) -> tuple[str, int, int]:
    return (r["task"], r["seed"], r["difficulty"])


def by_task(rows: list[dict[str, Any]]) -> dict[tuple[str, int, int], list[dict[str, Any]]]:
    """Trials per task, one row per trial id (a repeated row for the same trial is ignored)."""
    out: dict[tuple[str, int, int], dict[int, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        out[task_key(r)].setdefault(int(r["trial"]), r)
    return {k: [v[t] for t in sorted(v)] for k, v in sorted(out.items())}


# Each variant and model pair owns a fixed block of ids, so adding a run never renumbers
# rows that are already cited.
BLOCKS = {
    ("v0", "qwen2.5-14b"): 1,
    ("v1", "qwen2.5-14b"): 10,
    ("v0", "qwen3-4b"): 20,
    ("v1", "qwen3-4b"): 30,
    ("v0", "qwen3-8b"): 40,
}


def block_for(variant: str, model: str) -> int | None:
    return BLOCKS.get((variant, model))


def complete_tasks(
    groups: dict[tuple[str, int, int], list[dict[str, Any]]], trials: int
) -> dict[tuple[str, int, int], list[dict[str, Any]]]:
    return {k: v for k, v in groups.items() if len({r["trial"] for r in v}) >= trials}


def trial_rows(raw_dir: Path, root: Path) -> list[LedgerRow]:
    rows: list[LedgerRow] = []
    files = sorted(raw_dir.glob("trials-*.jsonl"))
    per_variant: dict[str, dict[tuple[str, int, int], list[dict[str, Any]]]] = {}
    metas: dict[str, dict[str, Any]] = {}
    for path in files:
        meta, trials = read_raw(path)
        n_trials = int(meta["trials"])
        groups = complete_tasks(by_task(trials), n_trials)
        if not groups:
            continue
        label = path.stem.removeprefix("trials-")
        start = block_for(str(meta["variant"]), str(meta["model"]))
        if start is None:
            continue  # a variant without an id block is not reported
        nid = start
        per_variant[label] = groups
        metas[label] = {**meta, "_path": path}
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id=meta["snapshot"],
            temperature=meta["temperature"],
            seed=None,
            config_hash=meta["config_hash"],
            hardware=meta["hardware"],
            raw_file=str(path.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        where = f"variant {meta['variant']}, {len(groups)} tasks x {n_trials} trials"
        for k in K_VALUES:
            if k > n_trials:
                continue
            successes = [sum(r["hidden_passed"] for r in v[:n_trials]) for v in groups.values()]
            ci = pass_hat_k_ci(successes, n_trials, k, seed=SEED)
            rows.append(
                LedgerRow(
                    id=f"AH-L{nid:03d}",
                    metric=f"hidden-check pass^{k}, {where}",
                    value=round(ci.estimate, 4),
                    ci_low=round(ci.low, 4),
                    ci_high=round(ci.high, 4),
                    ci_method=ci.method,
                    n=ci.n,
                    raw_row='"hidden_passed"',
                    **common,
                )
            )
            nid += 1
        flat = [r for v in groups.values() for r in v[:n_trials]]
        for metric, field in (
            ("mean training reward per trial", "reward"),
            ("mean tokens per trial", "tokens"),
            ("mean turns per trial", "turns"),
        ):
            ci = bootstrap_ci(np.array([float(r[field]) for r in flat]), seed=SEED)
            rows.append(
                LedgerRow(
                    id=f"AH-L{nid:03d}",
                    metric=f"{metric}, {where}",
                    value=round(ci.estimate, 4),
                    ci_low=round(ci.low, 4),
                    ci_high=round(ci.high, 4),
                    ci_method=ci.method,
                    n=ci.n,
                    raw_row=f'"{field}"',
                    **common,
                )
            )
            nid += 1
    rows += paired_rows(per_variant, metas, root)
    return rows


def paired_rows(
    per_variant: dict[str, dict[tuple[str, int, int], list[dict[str, Any]]]],
    metas: dict[str, dict[str, Any]],
    root: Path,
) -> list[LedgerRow]:
    """Paired differences between variants of the same model on the tasks both completed."""
    rows: list[LedgerRow] = []
    nid = 50
    labels = sorted(per_variant)
    for i, a in enumerate(labels):
        for b in labels[:i]:
            ma, mb = metas[a], metas[b]
            if ma["snapshot"] != mb["snapshot"]:
                continue
            shared = sorted(set(per_variant[a]) & set(per_variant[b]))
            # Variants are compared only with enough shared tasks for a task bootstrap to
            # mean something.
            if len(shared) < MIN_SHARED_TASKS:
                continue
            ta, tb = int(ma["trials"]), int(mb["trials"])
            pa = np.array(
                [np.mean([r["hidden_passed"] for r in per_variant[a][k][:ta]]) for k in shared]
            )
            pb = np.array(
                [np.mean([r["hidden_passed"] for r in per_variant[b][k][:tb]]) for k in shared]
            )
            res = paired_bootstrap(pa, pb, seed=SEED)
            tok_a = np.array(
                [np.mean([r["tokens"] for r in per_variant[a][k][:ta]]) for k in shared]
            )
            tok_b = np.array(
                [np.mean([r["tokens"] for r in per_variant[b][k][:tb]]) for k in shared]
            )
            tok = paired_bootstrap(tok_a, tok_b, seed=SEED)
            other = Path(mb["_path"]).name
            for metric, r in (
                (f"pass^1 difference, {ma['variant']} minus {mb['variant']}", res),
                (f"mean tokens per trial difference, {ma['variant']} minus {mb['variant']}", tok),
            ):
                rows.append(
                    LedgerRow(
                        id=f"AH-L{nid:03d}",
                        metric=f"{metric}, {len(shared)} shared tasks (paired with {other})",
                        value=round(r.estimate, 4),
                        ci_low=round(r.interval.low, 4),
                        ci_high=round(r.interval.high, 4),
                        ci_method=r.interval.method,
                        n=len(shared),
                        run_date=max(ma["run_date"], mb["run_date"]),
                        model_snapshot_id=ma["snapshot"],
                        temperature=ma["temperature"],
                        seed=SEED,
                        config_hash=f"{ma['config_hash']}+{mb['config_hash']}",
                        hardware=ma["hardware"],
                        raw_file=str(Path(ma["_path"]).relative_to(root)),
                        raw_row='"hidden_passed"',
                        git_commit=ma["git_commit"],
                    )
                )
                nid += 1
    return rows


def gateway_rows(raw: Path, root: Path) -> list[LedgerRow]:
    """AH-L100 on: success share and latency percentiles per gateway scenario."""
    if not raw.exists():
        return []
    meta, reqs = read_raw(raw)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in reqs:
        groups[r["scenario"]].append(r)
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id="n/a (stub backend, no model)",
        temperature=None,
        seed=SEED,
        config_hash=meta["config_hash"],
        hardware=meta["hardware"] + "; " + meta["engine"] + "; concurrency 1",
        raw_file=str(raw.relative_to(root)),
        git_commit=meta["git_commit"],
    )
    rows: list[LedgerRow] = []
    nid = 100
    for scenario in ("direct", "gateway_cache_miss", "gateway_cache_hit"):
        rs = groups.get(scenario, [])
        if not rs:
            continue
        ok = [r for r in rs if r["status"] == 200]
        k, n = len(ok), len(rs)
        if k == n:
            lo, hi, method = (
                1.0 - zero_count_upper_bound(n).high,
                1.0,
                "exact upper bound on failures",
            )
        else:
            cp = clopper_pearson(k, n)
            lo, hi, method = cp.low, cp.high, cp.method
        where = f"{scenario}, {len({r['run'] for r in rs})} runs"
        rows.append(
            LedgerRow(
                id=f"AH-L{nid:03d}",
                metric=f"gateway HTTP 200 share, {where}",
                value=round(k / n, 4),
                ci_low=round(lo, 4),
                ci_high=round(hi, 4),
                ci_method=method,
                n=n,
                raw_row=f'"scenario": "{scenario}"',
                **common,
            )
        )
        nid += 1
        by_run: dict[int, list[float]] = defaultdict(list)
        for r in ok:
            by_run[r["run"]].append(r["ms"])
        pct = latency_percentiles(list(by_run.values()), seed=SEED)
        for q in (50.0, 95.0):
            iv = pct[q]
            rows.append(
                LedgerRow(
                    id=f"AH-L{nid:03d}",
                    metric=f"gateway latency p{int(q)} ms, {where}",
                    value=round(iv.estimate, 4),
                    ci_low=round(iv.low, 4),
                    ci_high=round(iv.high, 4),
                    ci_method=iv.method,
                    n=len(ok),
                    raw_row=f'"scenario": "{scenario}"',
                    **common,
                )
            )
            nid += 1
    return rows


def probe_rows(raw: Path, root: Path) -> list[LedgerRow]:
    """AH-L150 on: sandbox escape probes, blocked out of attempted."""
    if not raw.exists():
        return []
    meta, results = read_raw(raw)
    locked = [r for r in results if r.get("config") == "locked"]
    if not locked:
        return []
    n = len(locked)
    blocked = sum(bool(r["blocked"]) for r in locked)
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id="n/a (no model)",
        temperature=None,
        seed=None,
        config_hash=meta["config_hash"],
        hardware=meta["hardware"] + "; " + meta["engine"],
        raw_file=str(raw.relative_to(root)),
        git_commit=meta["git_commit"],
    )
    if blocked == n:
        lo, hi, method = 1.0 - zero_count_upper_bound(n).high, 1.0, "exact upper bound on escapes"
    else:
        cp = clopper_pearson(blocked, n)
        lo, hi, method = cp.low, cp.high, cp.method
    escapes = n - blocked
    if escapes == 0:
        e_lo, e_hi, e_method = 0.0, zero_count_upper_bound(n).high, "exact upper bound, zero events"
    else:
        cp = clopper_pearson(escapes, n)
        e_lo, e_hi, e_method = cp.low, cp.high, cp.method
    return [
        LedgerRow(
            id="AH-L150",
            metric=f"sandbox escape probes blocked out of attempted ({blocked} of {n})",
            value=round(blocked / n, 4),
            ci_low=round(lo, 4),
            ci_high=round(hi, 4),
            ci_method=method,
            n=n,
            raw_row='"blocked"',
            **common,
        ),
        LedgerRow(
            id="AH-L151",
            metric=f"sandbox escapes per probe ({escapes} of {n})",
            value=round(escapes / n, 4),
            ci_low=round(e_lo, 4),
            ci_high=round(e_hi, 4),
            ci_method=e_method,
            n=n,
            raw_row='"blocked"',
            **common,
        ),
    ]
