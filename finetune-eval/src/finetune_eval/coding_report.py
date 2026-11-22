"""Coding scores, serving latency and the quality-latency Pareto set, as ledger rows."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from finetune_eval import coding
from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import (
    Interval,
    bootstrap_ci,
    latency_percentiles,
    ratio_bootstrap_ci,
    zero_count_upper_bound,
)

SEED = 20261120


def invalid_share(preds: list[list[str]], known: set[str]) -> Interval:
    """Share of predicted codes outside the code list, with an interval.

    Codes are nested in reports, so a nonzero share gets a cluster bootstrap over reports;
    zero invalid codes get the exact upper bound for zero events over the predicted codes;
    with no predicted code at all there is no information and the interval is [0, 1].
    """
    bad = [sum(1 for c in p if c not in known) for p in preds]
    tot = [len(p) for p in preds]
    if sum(tot) == 0:
        return Interval(0.0, 0.0, 1.0, "no predicted codes, no information", 0)
    if sum(bad) == 0:
        ub = zero_count_upper_bound(sum(tot))
        return Interval(0.0, 0.0, ub.high, ub.method + " over predicted codes", sum(tot))
    return ratio_bootstrap_ci(bad, tot, seed=SEED)


START = 100


def _load(raw: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    meta = json.loads(raw.with_suffix(".meta.json").read_text())
    rows = {}
    for line in raw.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["report_number"]] = r
    return meta, rows


def pareto(points: dict[str, tuple[float, float]]) -> set[str]:
    """Configurations not dominated on (higher quality, lower latency)."""
    keep = set()
    for name, (q, lat) in points.items():
        dominated = any(
            q2 >= q and l2 <= lat and (q2 > q or l2 < lat)
            for other, (q2, l2) in points.items()
            if other != name
        )
        if not dominated:
            keep.add(name)
    return keep


def ledger_rows(root: Path, examples: list[coding.Example], known: set[str]) -> list[LedgerRow]:
    out: list[LedgerRow] = []
    nid = START
    raws = sorted((root / "ledger" / "raw").glob("coding-*.jsonl"))
    if not raws:
        return out
    first_meta, _ = _load(raws[0])

    def add(
        meta: dict[str, Any],
        raw_file: str,
        metric: str,
        value: float,
        lo: float | None,
        hi: float | None,
        method: str,
        n: int,
        key: str,
        unit: str = "",
        notes: str = "",
        snapshot: str | None = None,
    ) -> None:
        nonlocal nid
        out.append(
            LedgerRow(
                id=f"FE-L{nid:03d}",
                metric=metric,
                value=round(value, 4),
                ci_low=None if lo is None else round(lo, 4),
                ci_high=None if hi is None else round(hi, 4),
                ci_method=method,
                n=n,
                run_date=meta["run_date"],
                model_snapshot_id=snapshot or meta["snapshot"],
                temperature=0.0,
                seed=SEED,
                config_hash=meta["config_hash"],
                hardware=meta["hardware"],
                raw_file=raw_file,
                raw_row=key,
                unit=unit,
                notes=notes,
                git_commit=meta["git_commit"],
            )
        )
        nid += 1

    golds_all = [list(e.gold) for e in examples]
    top1 = [list(e.candidates[:1]) for e in examples]
    cand_file = "artifacts/candidates-test-2025q1.jsonl"
    snap0 = "n/a (deterministic code; candidates from ontology-studio hybrid retrieval)"
    ci = coding.metric_ci(top1, golds_all, known, "hier_f1", SEED)
    add(
        first_meta,
        cand_file,
        "coding hierarchical micro-F1, retrieval top-1 baseline, all test reports",
        ci.estimate,
        ci.low,
        ci.high,
        ci.method,
        ci.n,
        '"candidates"',
        snapshot=snap0,
    )
    ceiling = ratio_bootstrap_ci(
        [sum(1 for g in e.gold if g in e.candidates) for e in examples],
        [len(e.gold) for e in examples],
        seed=SEED,
    )
    add(
        first_meta,
        cand_file,
        "share of silver gold codes present in the 20 candidates "
        "(ceiling for candidate-choosing systems)",
        ceiling.estimate,
        ceiling.low,
        ceiling.high,
        f"{ceiling.method} over {ceiling.n} reports",
        sum(len(e.gold) for e in examples),
        '"gold"',
        snapshot=snap0,
    )
    points: dict[str, tuple[float, float]] = {}
    by_num = {e.report_number: e for e in examples}
    for raw in raws:
        meta, rows = _load(raw)
        name = raw.stem.removeprefix("coding-")
        subset = [by_num[n] for n in sorted(rows) if n in by_num]
        preds = [rows[e.report_number]["pred"] for e in subset]
        golds = [list(e.gold) for e in subset]
        rel = str(raw.relative_to(root))
        h = coding.metric_ci(preds, golds, known, "hier_f1", SEED)
        add(
            meta,
            rel,
            f"coding hierarchical micro-F1, {name}",
            h.estimate,
            h.low,
            h.high,
            h.method,
            h.n,
            '"pred"',
        )
        e = coding.metric_ci(preds, golds, known, "exact_f1", SEED)
        add(
            meta,
            rel,
            f"coding exact micro-F1, {name}",
            e.estimate,
            e.low,
            e.high,
            e.method,
            e.n,
            '"pred"',
        )
        parse_fail = float(np.mean([not rows[x.report_number]["parse_ok"] for x in subset]))
        inv = invalid_share(preds, known)
        add(
            meta,
            rel,
            f"coding invalid-code share among predicted codes, {name}",
            inv.estimate,
            inv.low,
            inv.high,
            inv.method,
            inv.n,
            '"pred"',
            notes=f"unparseable replies: {parse_fail:.4f}",
        )
        base = [list(x.candidates[:1]) for x in subset]
        d, p = coding.diff_ci(preds, base, golds, known, "hier_f1", SEED)
        add(
            meta,
            rel,
            f"coding hierarchical micro-F1 difference, {name} minus retrieval top-1",
            d.estimate,
            d.low,
            d.high,
            d.method,
            d.n,
            '"pred"',
            notes=f"two-sided bootstrap p = {p:.4f}",
        )
        lat = latency_percentiles(
            [[rows[x.report_number]["seconds"] * 1000 for x in subset]], seed=SEED
        )
        for q in (50.0, 95.0):
            add(
                meta,
                rel,
                f"coding latency per report p{int(q)}, {name} (Ollama on CPU, "
                "concurrency 1, includes prompt processing)",
                lat[q].estimate,
                lat[q].low,
                lat[q].high,
                lat[q].method,
                lat[q].n,
                '"seconds"',
                unit="ms",
            )
        toks = sum(rows[x.report_number]["output_tokens"] for x in subset)
        secs = sum(rows[x.report_number]["seconds"] for x in subset)
        per_k = bootstrap_ci(
            np.asarray([rows[x.report_number]["seconds"] * 1000 for x in subset]), seed=SEED
        )
        add(
            meta,
            rel,
            f"coding model seconds per 1,000 reports, {name}",
            per_k.estimate,
            per_k.low,
            per_k.high,
            f"mean over reports, scaled; {per_k.method}",
            len(subset),
            '"seconds"',
            unit="s",
            notes=f"output tokens per second: {toks / secs:.2f}" if secs else "",
        )
        points[name] = (h.estimate, lat[50.0].estimate)
    front = pareto(points)
    for row in out:
        for name in points:
            if row.metric == f"coding hierarchical micro-F1, {name}":
                row.notes = (
                    "on the quality-latency Pareto front"
                    if name in front
                    else ("dominated: another configuration is at least as good and faster")
                )
    return out


def write(root: Path, rows: list[LedgerRow]) -> None:
    upsert_rows(root / "ledger" / "ledger.jsonl", rows)
