"""Interval estimates and paired tests used for every published number.

Defaults follow AGENTS.md section 6: percentile bootstrap intervals at 95%, seeded, with
at least 10,000 resamples. Callers that need fewer resamples must say so explicitly with
``min_resamples`` and justify it in their design note.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy import stats as sps

MIN_RESAMPLES = 10_000
FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class Interval:
    estimate: float
    low: float
    high: float
    method: str
    n: int
    alpha: float = 0.05
    n_resamples: int | None = None
    seed: int | None = None

    def contains(self, x: float) -> bool:
        return self.low <= x <= self.high

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class PairedResult:
    """Difference ``statistic(a) - statistic(b)`` with its interval and a two-sided p-value."""

    interval: Interval
    p_value: float

    @property
    def estimate(self) -> float:
        return self.interval.estimate

    @property
    def interval_contains_zero(self) -> bool:
        return self.interval.contains(0.0)


def _check_resamples(n_resamples: int, min_resamples: int) -> None:
    if n_resamples < min_resamples:
        raise ValueError(
            f"n_resamples={n_resamples} is below the minimum of {min_resamples}; "
            "pass min_resamples explicitly and justify it in the design note"
        )


def _as_1d(x: ArrayLike) -> FloatArray:
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError("expected a non-empty one-dimensional sequence")
    return arr


def _percentile_bounds(samples: FloatArray, alpha: float) -> tuple[float, float]:
    lo, hi = np.quantile(samples, [alpha / 2, 1 - alpha / 2])
    return float(lo), float(hi)


def bootstrap_ci(
    values: ArrayLike,
    statistic: Callable[..., FloatArray] = np.mean,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> Interval:
    """Percentile bootstrap interval for ``statistic`` over independent items.

    ``statistic`` must accept an ``axis`` keyword, as the NumPy reductions do.
    """
    _check_resamples(n_resamples, min_resamples)
    x = _as_1d(values)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, x.size, size=(n_resamples, x.size))
    boot = np.asarray(statistic(x[idx], axis=1), dtype=np.float64)
    lo, hi = _percentile_bounds(boot, alpha)
    return Interval(
        float(statistic(x)), lo, hi, "percentile bootstrap", int(x.size), alpha, n_resamples, seed
    )


def ratio_bootstrap_ci(
    numerators: ArrayLike,
    denominators: ArrayLike,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> Interval:
    """Percentile bootstrap for a ratio of sums, resampling whole units.

    For a share counted over items nested in units (codes within reports), the units are
    the independent draws; resampling them keeps the correlation within a unit, which an
    interval over items would ignore (a cluster bootstrap).
    """
    _check_resamples(n_resamples, min_resamples)
    num, den = _as_1d(numerators), _as_1d(denominators)
    if num.size != den.size:
        raise ValueError("numerators and denominators differ in length")
    if den.sum() <= 0:
        raise ValueError("denominators sum to zero")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, num.size, size=(n_resamples, num.size))
    d = den[idx].sum(axis=1)
    keep = d > 0
    boot = num[idx].sum(axis=1)[keep] / d[keep]
    lo, hi = _percentile_bounds(boot, alpha)
    return Interval(
        float(num.sum() / den.sum()),
        lo,
        hi,
        "cluster percentile bootstrap (ratio of sums)",
        int(num.size),
        alpha,
        n_resamples,
        seed,
    )


def correlation_bootstrap_ci(
    a: ArrayLike,
    b: ArrayLike,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> Interval:
    """Pearson correlation with a percentile bootstrap over paired items.

    Resamples in which either variable has no variance have no correlation and are
    dropped; the interval is computed from the rest.
    """
    _check_resamples(n_resamples, min_resamples)
    x, y = _as_1d(a), _as_1d(b)
    if x.size != y.size:
        raise ValueError("a and b differ in length")
    if x.std() == 0 or y.std() == 0:
        raise ValueError("a variable has no variance")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, x.size, size=(n_resamples, x.size))
    xs, ys = x[idx], y[idx]
    xc = xs - xs.mean(axis=1, keepdims=True)
    yc = ys - ys.mean(axis=1, keepdims=True)
    den = np.sqrt((xc**2).sum(axis=1) * (yc**2).sum(axis=1))
    keep = den > 0
    boot = (xc * yc).sum(axis=1)[keep] / den[keep]
    lo, hi = _percentile_bounds(boot, alpha)
    return Interval(
        float(np.corrcoef(x, y)[0, 1]),
        lo,
        hi,
        "percentile bootstrap (paired items)",
        int(x.size),
        alpha,
        n_resamples,
        seed,
    )


def paired_bootstrap(
    a: ArrayLike,
    b: ArrayLike,
    statistic: Callable[..., FloatArray] = np.mean,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> PairedResult:
    """Paired bootstrap of ``statistic(a) - statistic(b)``, resampling items jointly.

    The p-value is the two-sided bootstrap p-value: twice the smaller tail mass of the
    resampled differences on either side of zero, capped at 1.
    """
    _check_resamples(n_resamples, min_resamples)
    xa, xb = _as_1d(a), _as_1d(b)
    if xa.size != xb.size:
        raise ValueError("paired samples must have the same length")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, xa.size, size=(n_resamples, xa.size))
    diffs = np.asarray(statistic(xa[idx], axis=1) - statistic(xb[idx], axis=1), dtype=np.float64)
    return _paired_result(
        float(statistic(xa) - statistic(xb)), diffs, xa.size, alpha, n_resamples, seed
    )


def paired_bootstrap_metric(
    n: int,
    metric_diff: Callable[[NDArray[np.int64]], float],
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> PairedResult:
    """Paired bootstrap for metrics that do not decompose over items (F1, AC2, recall@k).

    ``metric_diff(indices)`` returns metric(system A) - metric(system B) computed on the
    items at ``indices``; it is called once on ``arange(n)`` and once per resample.
    """
    _check_resamples(n_resamples, min_resamples)
    if n <= 0:
        raise ValueError("n must be positive")
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_resamples, dtype=np.float64)
    for r in range(n_resamples):
        diffs[r] = metric_diff(rng.integers(0, n, size=n))
    estimate = float(metric_diff(np.arange(n)))
    return _paired_result(estimate, diffs, n, alpha, n_resamples, seed)


def _paired_result(
    estimate: float, diffs: FloatArray, n: int, alpha: float, n_resamples: int, seed: int
) -> PairedResult:
    lo, hi = _percentile_bounds(diffs, alpha)
    tail = min(float(np.mean(diffs <= 0.0)), float(np.mean(diffs >= 0.0)))
    p = min(1.0, 2.0 * tail)
    return PairedResult(
        Interval(estimate, lo, hi, "paired percentile bootstrap", n, alpha, n_resamples, seed), p
    )


def paired_permutation_test(
    a: ArrayLike,
    b: ArrayLike,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    min_resamples: int = MIN_RESAMPLES,
) -> float:
    """Two-sided sign-flip permutation test on the mean paired difference.

    Enumerates all 2**n sign patterns when that is no more than ``n_resamples``;
    otherwise draws random sign patterns and uses the (count + 1) / (R + 1) estimate.
    """
    xa, xb = _as_1d(a), _as_1d(b)
    if xa.size != xb.size:
        raise ValueError("paired samples must have the same length")
    d = xa - xb
    observed = abs(float(d.mean()))
    tol = 1e-12 * max(1.0, observed)
    if 2**d.size <= n_resamples:
        signs = np.array(list(itertools.product((1.0, -1.0), repeat=d.size)))
        stats_ = np.abs((signs * d).mean(axis=1))
        return float(np.mean(stats_ >= observed - tol))
    _check_resamples(n_resamples, min_resamples)
    rng = np.random.default_rng(seed)
    signs = rng.choice(np.array([1.0, -1.0]), size=(n_resamples, d.size))
    stats_ = np.abs((signs * d).mean(axis=1))
    return float((np.sum(stats_ >= observed - tol) + 1) / (n_resamples + 1))


def wilson_interval(k: int, n: int, alpha: float = 0.05) -> Interval:
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n and n > 0")
    ci = sps.binomtest(k, n).proportion_ci(confidence_level=1 - alpha, method="wilson")
    return Interval(k / n, float(ci.low), float(ci.high), "Wilson score", n, alpha)


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> Interval:
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n and n > 0")
    ci = sps.binomtest(k, n).proportion_ci(confidence_level=1 - alpha, method="exact")
    return Interval(k / n, float(ci.low), float(ci.high), "Clopper-Pearson exact", n, alpha)


def zero_count_upper_bound(n: int, alpha: float = 0.05) -> Interval:
    """Exact one-sided upper bound on a rate when 0 events are seen in n trials.

    Solves (1 - p)^n = alpha, so p = 1 - alpha^(1/n). The rule of three (3/n) is its
    large-n approximation at alpha = 0.05.
    """
    if n <= 0:
        raise ValueError("n must be positive")
    upper = 1.0 - alpha ** (1.0 / n)
    return Interval(0.0, 0.0, upper, "exact one-sided upper bound for zero events", n, alpha)


def rule_of_three(n: int) -> float:
    if n <= 0:
        raise ValueError("n must be positive")
    return 3.0 / n


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Unbiased estimate of pass^k (all k of k trials succeed) from c successes in n trials.

    Equals C(c, k) / C(n, k), the estimator used by tau-bench.
    """
    if not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError("need 0 <= c <= n and 1 <= k <= n")
    return math.comb(c, k) / math.comb(n, k)


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased estimate of pass@k (at least one of k succeeds): 1 - C(n-c, k) / C(n, k)."""
    if not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError("need 0 <= c <= n and 1 <= k <= n")
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_hat_k_ci(
    successes: Sequence[int],
    trials: int,
    k: int,
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> Interval:
    """Mean pass^k over tasks with a bootstrap interval that resamples tasks."""
    _check_resamples(n_resamples, min_resamples)
    per_task = np.array([pass_hat_k(trials, c, k) for c in successes], dtype=np.float64)
    ci = bootstrap_ci(
        per_task, seed=seed, n_resamples=n_resamples, alpha=alpha, min_resamples=min_resamples
    )
    return Interval(
        ci.estimate, ci.low, ci.high, f"pass^{k}, task bootstrap", ci.n, alpha, n_resamples, seed
    )


def latency_percentiles(
    runs: Sequence[Sequence[float]],
    quantiles: Sequence[float] = (50.0, 95.0),
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
) -> dict[float, Interval]:
    """Latency percentiles with bootstrap intervals over repeated runs.

    With two or more runs, whole runs are resampled (a cluster bootstrap), so the
    interval reflects run-to-run variation. With a single run, requests are resampled
    and the method string says so.
    """
    _check_resamples(n_resamples, min_resamples)
    clean = [np.asarray(r, dtype=np.float64) for r in runs if len(r) > 0]
    if not clean:
        raise ValueError("no latency samples")
    pooled = np.concatenate(clean)
    rng = np.random.default_rng(seed)
    out: dict[float, Interval] = {}
    boot = np.empty((n_resamples, len(quantiles)), dtype=np.float64)
    if len(clean) >= 2:
        method = "percentile, run-level cluster bootstrap"
        for r in range(n_resamples):
            pick = rng.integers(0, len(clean), size=len(clean))
            boot[r] = np.percentile(np.concatenate([clean[i] for i in pick]), quantiles)
    else:
        method = "percentile, request-level bootstrap (single run)"
        idx = rng.integers(0, pooled.size, size=(n_resamples, pooled.size))
        boot = np.percentile(pooled[idx], quantiles, axis=1).T
    point = np.percentile(pooled, quantiles)
    for j, q in enumerate(quantiles):
        lo, hi = _percentile_bounds(boot[:, j], alpha)
        out[float(q)] = Interval(
            float(point[j]), lo, hi, method, int(pooled.size), alpha, n_resamples, seed
        )
    return out
