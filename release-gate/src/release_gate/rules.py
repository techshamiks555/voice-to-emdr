"""Gate rules: each turns baseline and candidate evidence into pass, block or report.

A drop blocks only when a paired test finds it (bootstrap interval wholly on the worse
side, or the betting e-process rejecting), never on a raw floor. Missing evidence fails
closed: too few shared items, absent files and missing metadata all block.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from loopkit.manifest import GateRule
from loopkit.sequential import paired_regression_eprocess
from loopkit.stats import paired_bootstrap
from release_gate.scores import Scores

SEED = 20261121
Status = Literal["pass", "block", "report"]


@dataclass
class Decision:
    module: str
    suite: str
    rule: str
    metric: str
    status: Status
    detail: str
    numbers: dict[str, Any] = field(default_factory=dict)


def sign_test_p(worse: int, better: int) -> float:
    """One-sided exact sign test: P(at least ``worse`` of the changed items got worse) when
    each changed item is equally likely to get worse or better."""
    n = worse + better
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(worse, n + 1)) / (1 << n)


def _paired(base: Scores, cand: Scores) -> tuple[list[str], np.ndarray, np.ndarray]:
    shared = sorted(set(base.items) & set(cand.items))
    b = np.array([base.items[k] for k in shared], dtype=float)
    c = np.array([cand.items[k] for k in shared], dtype=float)
    return shared, b, c


def evaluate(
    module: str,
    suite: str,
    rule: GateRule,
    base: Scores | None,
    cand: Scores | None,
    ledger_value: float | None = None,
) -> Decision:
    def d(status: Status, detail: str, **numbers: Any) -> Decision:
        return Decision(module, suite, rule.kind, rule.metric, status, detail, numbers)

    if rule.kind == "slo_max":
        if ledger_value is None or rule.threshold is None:
            return d("block", f"no ledger value for {rule.ledger_id or rule.metric}")
        ok = ledger_value <= rule.threshold
        return d(
            "pass" if ok else "block",
            f"{rule.metric} {ledger_value} {'<=' if ok else '>'} {rule.threshold}",
            value=ledger_value,
            threshold=rule.threshold,
        )
    if cand is None:
        return d("block", "candidate item scores not found")
    if rule.kind == "floor_report_only":
        mean = float(np.mean(list(cand.items.values()))) if cand.items else float("nan")
        return d("report", f"candidate mean {mean:.4f} over {len(cand.items)} items", mean=mean)
    if rule.kind == "zero_misses":
        if not cand.items:
            return d("block", "the candidate has no items for a zero-tolerance suite")
        misses = sorted(k for k, v in cand.items.items() if v < 1.0)
        lost = sorted(set(base.items) - set(cand.items)) if base else []
        if misses or lost:
            return d(
                "block",
                f"{len(misses)} miss(es), {len(lost)} item(s) missing from the candidate",
                misses=misses[:10],
                lost=lost[:10],
            )
        return d("pass", f"no misses in {len(cand.items)} items", n=len(cand.items))
    if base is None:
        return d("block", "baseline item scores not found")
    lost = sorted(set(base.items) - set(cand.items))
    if lost:
        # Dropping items could hide a regression; the paired rules fail closed instead.
        return d(
            "block",
            f"{len(lost)} baseline item(s) missing from the candidate",
            lost=lost[:10],
        )
    shared, b, c = _paired(base, cand)
    if len(shared) < 2:
        return d("block", f"only {len(shared)} shared items; cannot test")
    higher = rule.direction == "higher_is_better"
    if rule.kind == "paired_bootstrap":
        res = paired_bootstrap(c, b, seed=SEED)
        iv = res.interval
        binary = bool(np.all(np.isin(b, (0.0, 1.0))) and np.all(np.isin(c, (0.0, 1.0))))
        if binary:
            # For 0/1 scores the exact sign (McNemar) test on the items that changed decides:
            # a bootstrap of a few changed items among hundreds of ties is too eager.
            worse_n = (
                int(np.sum((b == 1) & (c == 0))) if higher else int(np.sum((b == 0) & (c == 1)))
            )
            better_n = (
                int(np.sum((b == 0) & (c == 1))) if higher else int(np.sum((b == 1) & (c == 0)))
            )
            p_sign = sign_test_p(worse_n, better_n)
            worse = p_sign < rule.alpha / 2
            test = f"sign test p={p_sign:.4f} on {worse_n} worse and {better_n} better items"
        else:
            worse = iv.high < 0.0 if higher else iv.low > 0.0
            p_sign = None
            test = "paired percentile bootstrap"
        return d(
            "block" if worse else "pass",
            f"candidate minus baseline {iv.estimate:+.4f} [{iv.low:+.4f}, {iv.high:+.4f}] "
            f"over {len(shared)} items ({rule.direction.replace('_', ' ')}); {test}"
            + (": a significant drop" if worse else ": no significant drop"),
            estimate=round(iv.estimate, 6),
            ci=[round(iv.low, 6), round(iv.high, 6)],
            n=len(shared),
            p_value=round(res.p_value, 6),
            sign_test_p=None if p_sign is None else round(p_sign, 6),
        )
    if rule.kind == "eprocess":
        if np.any((b < 0) | (b > 1) | (c < 0) | (c > 1)):
            return d("block", "e-process needs scores in [0, 1]")
        base_s, cand_s = (b, c) if higher else (1 - b, 1 - c)
        res_e = paired_regression_eprocess(base_s.tolist(), cand_s.tolist(), alpha=rule.alpha)
        return d(
            "block" if res_e.rejected else "pass",
            f"e-process max capital {res_e.max_capital:.3f} (threshold {1 / rule.alpha:.0f})"
            + (f": regression detected at item {res_e.stopped_at}" if res_e.rejected else ""),
            max_capital=round(res_e.max_capital, 6),
            stopped_at=res_e.stopped_at,
            n=res_e.n,
        )
    return d("block", f"unknown rule kind {rule.kind}")
