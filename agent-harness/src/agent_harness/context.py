"""Context P&L: what each context component buys in quality, per token it costs.

A prompt is built from named components (instructions, schema, example, glossary...).
The value of a set of components is a quality score measured with only those
components present. Shapley values split the quality of the full prompt fairly among
components (exact over all subsets for a handful of components; Monte Carlo over
permutations otherwise, after Strumbelj and Kononenko 2010); leave-one-out shows what
removing each one costs. Dividing by each component's tokens gives quality per 1,000
tokens. Prompt-cache reuse is counted separately: a component that sits in a shared
prefix costs prompt evaluation once per session, not once per call.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

Value = Callable[[frozenset[str]], float]


def shapley_exact(players: Sequence[str], value: Value) -> dict[str, float]:
    n = len(players)
    if n > 12:
        raise ValueError("exact Shapley over more than 12 components is too expensive")
    cache: dict[frozenset[str], float] = {}

    def v(s: frozenset[str]) -> float:
        if s not in cache:
            cache[s] = value(s)
        return cache[s]

    out = dict.fromkeys(players, 0.0)
    for p in players:
        others = [q for q in players if q != p]
        for size in range(n):
            weight = math.factorial(size) * math.factorial(n - size - 1) / math.factorial(n)
            for subset in itertools.combinations(others, size):
                s = frozenset(subset)
                out[p] += weight * (v(s | {p}) - v(s))
    return out


def shapley_sampled(
    players: Sequence[str], value: Value, permutations: int, seed: int
) -> dict[str, float]:
    """Monte Carlo Shapley: average marginal contributions over random orderings."""
    rng = random.Random(seed)
    cache: dict[frozenset[str], float] = {}

    def v(s: frozenset[str]) -> float:
        if s not in cache:
            cache[s] = value(s)
        return cache[s]

    totals = dict.fromkeys(players, 0.0)
    order = list(players)
    for _ in range(permutations):
        rng.shuffle(order)
        current: frozenset[str] = frozenset()
        before = v(current)
        for p in order:
            nxt = current | {p}
            after = v(nxt)
            totals[p] += after - before
            current, before = nxt, after
    return {p: totals[p] / permutations for p in players}


def leave_one_out(players: Sequence[str], value: Value) -> dict[str, float]:
    full = frozenset(players)
    v_full = value(full)
    return {p: v_full - value(full - {p}) for p in players}


@dataclass(frozen=True)
class Line:
    component: str
    tokens: int
    shapley: float
    leave_one_out: float

    @property
    def per_1k_tokens(self) -> float:
        return 1000.0 * self.shapley / self.tokens if self.tokens else float("nan")


def statement(
    tokens: dict[str, int], shapley: dict[str, float], loo: dict[str, float]
) -> list[Line]:
    """One line per component, highest quality per token first."""
    lines = [Line(c, tokens[c], shapley[c], loo[c]) for c in tokens]
    return sorted(lines, key=lambda line: -line.per_1k_tokens if line.tokens else 0.0)


def prefix_cost(component_tokens: Sequence[int], calls: int, cached_prefix: int) -> int:
    """Prompt tokens evaluated over ``calls`` calls when the first ``cached_prefix``
    components form a prefix that the server's prompt cache reuses after the first call."""
    prefix = sum(component_tokens[:cached_prefix])
    rest = sum(component_tokens[cached_prefix:])
    return prefix + calls * rest if calls else 0
