"""Chance-corrected agreement: Gwet's AC1/AC2 and Krippendorff's alpha.

Ratings are a units-by-raters table; ``None`` or NaN marks a missing rating. Gwet's
coefficient follows the raw-ratings formulation in Gwet's irrCAC reference code
(percent agreement over units rated by two or more raters, chance agreement from the
category prevalences). Krippendorff's alpha uses the coincidence-matrix formulation
of Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability".
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Sequence
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from loopkit.stats import MIN_RESAMPLES, Interval, _check_resamples, _percentile_bounds

Rating = Hashable | None
Table = Sequence[Sequence[Rating]]
WeightName = Literal["identity", "linear", "quadratic", "ordinal", "radical", "ratio"]
Level = Literal["nominal", "ordinal", "interval", "ratio"]


def _missing(x: object) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def _categories(table: Table, categories: Sequence[Hashable] | None) -> list[Hashable]:
    if categories is not None:
        return list(categories)
    seen = {x for row in table for x in row if not _missing(x)}
    return sorted(seen)  # type: ignore[type-var]


def _counts(table: Table, cats: list[Hashable]) -> NDArray[np.float64]:
    pos = {c: i for i, c in enumerate(cats)}
    counts = np.zeros((len(table), len(cats)), dtype=np.float64)
    for u, row in enumerate(table):
        for x in row:
            if _missing(x):
                continue
            if x not in pos:
                raise ValueError(f"rating {x!r} is not in the category list")
            counts[u, pos[x]] += 1
    return counts


def gwet_weights(cats: Sequence[Hashable], kind: WeightName = "identity") -> NDArray[np.float64]:
    """Agreement weights in Gwet's definitions; numeric categories are needed except for
    identity and ordinal weights, which use only the category order."""
    q = len(cats)
    if kind == "identity":
        return np.eye(q)
    if kind == "ordinal":
        ranks = np.arange(q, dtype=np.float64)
        span = np.abs(ranks[:, None] - ranks[None, :]) + 1
        m = span * (span - 1) / 2
        return np.asarray(1 - m / m.max(), dtype=np.float64) if m.max() > 0 else np.eye(q)
    x = np.asarray(cats, dtype=np.float64)
    lo, hi = x.min(), x.max()
    if hi == lo:
        return np.ones((q, q))
    d = np.abs(x[:, None] - x[None, :])
    if kind == "linear":
        return np.asarray(1 - d / (hi - lo), dtype=np.float64)
    if kind == "quadratic":
        return np.asarray(1 - (d / (hi - lo)) ** 2, dtype=np.float64)
    if kind == "radical":
        return np.asarray(1 - np.sqrt(d) / math.sqrt(hi - lo), dtype=np.float64)
    if kind == "ratio":
        s = x[:, None] + x[None, :]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = np.where(s == 0, 0.0, (d / s) ** 2)
        return np.asarray(1 - r / ((hi - lo) / (hi + lo)) ** 2, dtype=np.float64)
    raise ValueError(f"unknown weight kind {kind!r}")


def _gwet_from_counts(counts: NDArray[np.float64], w: NDArray[np.float64]) -> float:
    q = counts.shape[1]
    r_i = counts.sum(axis=1)
    rated = r_i >= 1
    counts, r_i = counts[rated], r_i[rated]
    if counts.shape[0] == 0:
        raise ValueError("no rated units")
    two = r_i >= 2
    if not two.any():
        raise ValueError("no unit has two or more ratings")
    weighted = counts @ w.T
    per_unit = (counts * (weighted - 1)).sum(axis=1)
    pa = float(np.sum(per_unit[two] / (r_i[two] * (r_i[two] - 1))) / two.sum())
    pi = (counts / r_i[:, None]).mean(axis=0)
    pe = float(w.sum() * np.sum(pi * (1 - pi)) / (q * (q - 1))) if q >= 2 else 1e-15
    return (pa - pe) / (1 - pe)


def gwet_ac(
    table: Table,
    categories: Sequence[Hashable] | None = None,
    weights: WeightName = "identity",
) -> float:
    """Gwet's AC1 (identity weights) or AC2 (any other weights) for any number of raters."""
    cats = _categories(table, categories)
    return _gwet_from_counts(_counts(table, cats), gwet_weights(cats, weights))


def _delta2(cats: list[Hashable], level: Level, n_c: NDArray[np.float64]) -> NDArray[np.float64]:
    q = len(cats)
    if level == "nominal":
        return np.asarray(1 - np.eye(q), dtype=np.float64)
    if level == "ordinal":
        d = np.zeros((q, q))
        cum = np.concatenate([[0.0], np.cumsum(n_c)])
        for c in range(q):
            for k in range(q):
                lo, hi = min(c, k), max(c, k)
                d[c, k] = (cum[hi + 1] - cum[lo] - (n_c[c] + n_c[k]) / 2) ** 2
        return d
    x = np.asarray(cats, dtype=np.float64)
    if level == "interval":
        return np.asarray((x[:, None] - x[None, :]) ** 2, dtype=np.float64)
    if level == "ratio":
        s = x[:, None] + x[None, :]
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.asarray(
                np.where(s == 0, 0.0, ((x[:, None] - x[None, :]) / s) ** 2), dtype=np.float64
            )
    raise ValueError(f"unknown level {level!r}")


def _alpha_from_counts(counts: NDArray[np.float64], cats: list[Hashable], level: Level) -> float:
    m_u = counts.sum(axis=1)
    pairable = m_u >= 2
    counts, m_u = counts[pairable], m_u[pairable]
    if counts.shape[0] == 0:
        raise ValueError("no unit has two or more ratings")
    q = counts.shape[1]
    o = np.zeros((q, q))
    for row, m in zip(counts, m_u, strict=True):
        o += (np.outer(row, row) - np.diag(row)) / (m - 1)
    n_c = o.sum(axis=1)
    n = n_c.sum()
    d2 = _delta2(cats, level, n_c)
    d_o = float((o * d2).sum() / n)
    d_e = float((np.outer(n_c, n_c) * d2).sum() / (n * (n - 1)))
    if d_e == 0:
        raise ValueError("no variation in the ratings: alpha is undefined")
    return 1.0 - d_o / d_e


def krippendorff_alpha(
    table: Table,
    level: Level = "nominal",
    categories: Sequence[Hashable] | None = None,
) -> float:
    """Krippendorff's alpha for units-by-raters data with missing ratings."""
    cats = _categories(table, categories)
    return _alpha_from_counts(_counts(table, cats), cats, level)


def agreement_ci(
    table: Table,
    coefficient: Callable[[Table], float],
    *,
    seed: int,
    n_resamples: int = MIN_RESAMPLES,
    alpha: float = 0.05,
    min_resamples: int = MIN_RESAMPLES,
    method_name: str = "agreement",
) -> Interval:
    """Percentile bootstrap interval for an agreement coefficient, resampling units.

    Resamples where the coefficient is undefined (for example no variation) are dropped,
    and the number kept is reflected in ``n_resamples`` of the result.
    """
    _check_resamples(n_resamples, min_resamples)
    rows = list(table)
    rng = np.random.default_rng(seed)
    vals: list[float] = []
    for _ in range(n_resamples):
        pick = rng.integers(0, len(rows), size=len(rows))
        try:
            vals.append(coefficient([rows[i] for i in pick]))
        except ValueError:
            continue
    if not vals:
        raise ValueError("coefficient undefined on every resample")
    lo, hi = _percentile_bounds(np.asarray(vals), alpha)
    return Interval(
        coefficient(rows),
        lo,
        hi,
        f"{method_name}, unit bootstrap",
        len(rows),
        alpha,
        len(vals),
        seed,
    )
