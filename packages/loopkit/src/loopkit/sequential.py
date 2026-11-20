"""Sequential test by betting: an anytime-valid e-process for a mean shift.

Tests H0: E[X] <= m for observations X in [0, 1] (one-sided). The capital process

    K_t = prod_{i<=t} (1 + lambda_i * (X_i - m)),   0 <= lambda_i < 1 / m,

is a nonnegative supermartingale under H0 when each lambda_i depends only on
X_1..X_{i-1}. By Ville's inequality, P(sup_t K_t >= 1/alpha) <= alpha under H0, so the
test may stop at any time and reject once K_t >= 1/alpha. Bets use the predictable
plug-in rule of Waudby-Smith and Ramdas, "Estimating means of bounded random variables
by betting" (JRSS-B, 2023), truncated to keep the capital positive.

For a paired regression check, map each item difference D = baseline - candidate on a
[0, 1] metric to X = (D + 1) / 2 and test m = 1/2: rejecting H0 means the candidate is
worse on average.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass
class BettingEProcess:
    """One-sided betting e-process for H0: E[X] <= m with X in [0, 1]."""

    m: float = 0.5
    alpha: float = 0.05
    max_fraction: float = 0.5
    capital: float = 1.0
    t: int = 0
    _sum: float = 0.0
    _sum_sq_dev: float = 0.25
    history: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0.0 < self.m < 1.0:
            raise ValueError("m must be in (0, 1)")
        if not 0.0 < self.max_fraction < 1.0:
            raise ValueError("max_fraction must be in (0, 1)")

    @property
    def threshold(self) -> float:
        return 1.0 / self.alpha

    @property
    def rejected(self) -> bool:
        return self.capital >= self.threshold

    def next_bet(self) -> float:
        """Predictable plug-in bet from observations seen so far."""
        t = self.t + 1
        mean = (0.5 + self._sum) / t
        var = self._sum_sq_dev / t
        raw = math.sqrt(2.0 * math.log(1.0 / self.alpha) / (var * t * math.log(1.0 + t)))
        # Bet only when the running mean points away from H0, and never more than a
        # fixed fraction of the maximum bet that keeps the capital positive.
        if mean <= self.m:
            return 0.0
        return min(raw, self.max_fraction / self.m)

    def update(self, x: float, bet: float | None = None) -> float:
        if not 0.0 <= x <= 1.0:
            raise ValueError("observations must lie in [0, 1]")
        lam = self.next_bet() if bet is None else bet
        if not 0.0 <= lam < 1.0 / self.m:
            raise ValueError("bet outside [0, 1/m)")
        self.capital *= 1.0 + lam * (x - self.m)
        mean_before = (0.5 + self._sum) / (self.t + 1)
        self.t += 1
        self._sum += x
        self._sum_sq_dev += (x - mean_before) ** 2
        self.history.append(self.capital)
        return self.capital

    def run(self, xs: Iterable[float]) -> SequentialResult:
        stopped_at: int | None = None
        for x in xs:
            self.update(x)
            if stopped_at is None and self.rejected:
                stopped_at = self.t
        return SequentialResult(
            rejected=stopped_at is not None,
            stopped_at=stopped_at,
            final_capital=self.capital,
            max_capital=max(self.history, default=1.0),
            n=self.t,
            alpha=self.alpha,
        )


@dataclass(frozen=True)
class SequentialResult:
    rejected: bool
    stopped_at: int | None
    final_capital: float
    max_capital: float
    n: int
    alpha: float


def paired_regression_eprocess(
    baseline: Iterable[float], candidate: Iterable[float], alpha: float = 0.05
) -> SequentialResult:
    """Anytime-valid test that the candidate scores lower than the baseline on average.

    Scores must lie in [0, 1]. Items are consumed in the order given.
    """
    xs = []
    for b, c in zip(baseline, candidate, strict=True):
        if not (0.0 <= b <= 1.0 and 0.0 <= c <= 1.0):
            raise ValueError("scores must lie in [0, 1]")
        xs.append((b - c + 1.0) / 2.0)
    return BettingEProcess(m=0.5, alpha=alpha).run(xs)
