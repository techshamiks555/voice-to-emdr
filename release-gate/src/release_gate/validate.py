"""Gate validation: plant regressions and clean changes, count catches and false blocks.

The baseline is a real suite's committed item scores (ontology-studio search, hybrid
recall@5 per question, and its change-gate outcomes). Planted regressions: a drop of a
given size made by turning successes into failures, a missing snapshot in the run
metadata, one miss in a zero-tolerance suite, and an SLO value over its threshold.
Clean changes: an identical rerun, the same items in another order, and noise under no
effect: a random number of items change, each one getting worse or better with
probability one half. Planted drops carry the same noise
plus a net loss of size * n items, so small drops are hard to see, as they should be.
Every trial is seeded, so the counts reproduce exactly.
"""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass
from typing import Any

from loopkit.manifest import GateRule, ItemScores
from release_gate.rules import evaluate
from release_gate.scores import Scores, missing_meta

PAIRED = GateRule(kind="paired_bootstrap", metric="recall_at_5")
EPROC = GateRule(kind="eprocess", metric="recall_at_5")
ZERO = GateRule(kind="zero_misses", metric="seeded_invalid_rejected_share")
SLO = GateRule(kind="slo_max", metric="latency_p95_ms", threshold=500.0)


@dataclass(frozen=True)
class Trial:
    kind: str  # planted regression type or clean change type
    planted: bool
    size: float
    seed: int
    blocked: bool
    by: tuple[str, ...]


def _flip(items: dict[str, float], frm: float, to: float, n: int, rng: random.Random) -> int:
    pool = [k for k, v in items.items() if v == frm]
    chosen = rng.sample(pool, min(n, len(pool)))
    for k in chosen:
        items[k] = to
    return len(chosen)


def _split(rng: random.Random, noise_flips: int) -> tuple[int, int]:
    """Under no effect each changed item is equally likely to get worse or better: draw
    how many items change, then send each one down or up with probability one half."""
    changed = rng.randint(0, 2 * noise_flips)
    down = sum(rng.random() < 0.5 for _ in range(changed))
    return down, changed - down


def _noisy(items: dict[str, float], down: int, up: int, rng: random.Random) -> dict[str, float]:
    """Turn ``down`` successes into failures and ``up`` other failures into successes."""
    out = dict(items)
    wins = sorted(k for k, v in items.items() if v == 1.0)
    losses = sorted(k for k, v in items.items() if v == 0.0)
    for k in rng.sample(wins, min(down, len(wins))):
        out[k] = 0.0
    for k in rng.sample(losses, min(up, len(losses))):
        out[k] = 1.0
    return out


def _search_decisions(base: Scores, cand: Scores, meta_required: list[str]) -> list[str]:
    by = []
    loc = ItemScores(file="-", key=["qid"], score="recall_at_5", meta_required=meta_required)
    if missing_meta(cand, loc):  # the gate's own metadata check
        by.append("metadata")
    for rule in (PAIRED, EPROC):
        if evaluate("v", "search", rule, base, cand).status == "block":
            by.append(rule.kind)
    return by


def run(
    search: Scores,
    gates: Scores,
    *,
    trials: int = 200,
    drop_sizes: tuple[float, ...] = (0.01, 0.02, 0.05),
    noise_flips: int = 10,
    seed: int = 20261121,
) -> list[Trial]:
    out: list[Trial] = []
    n = len(search.items)
    required = ["snapshot"]
    for t in range(trials):
        s = seed + t
        rng = random.Random(s)
        for size in drop_sizes:
            # A drop arrives with the same per-item noise as a clean change: some items
            # get worse and some better, with a net loss of size * n items.
            d = max(1, round(size * n))
            down, up = _split(rng, noise_flips)
            cand = Scores(
                _noisy(search.items, down + d, up, rng),
                copy.deepcopy(search.meta),
                "",
            )
            out.append(
                Trial("drop", True, size, s, *_blocked(_search_decisions(search, cand, required)))
            )
        cand = Scores(
            dict(search.items), {k: v for k, v in search.meta.items() if k != "snapshot"}, ""
        )
        out.append(
            Trial(
                "missing_metadata",
                True,
                0.0,
                s,
                *_blocked(_search_decisions(search, cand, required)),
            )
        )
        g = Scores(dict(gates.items), dict(gates.meta), "")
        _flip(g.items, 1.0, 0.0, 1, rng)
        zero = evaluate("v", "change-gates", ZERO, gates, g).status == "block"
        out.append(
            Trial("zero_tolerance_miss", True, 1.0, s, zero, ("zero_misses",) if zero else ())
        )
        over = 500.0 * (1.0 + rng.uniform(0.01, 0.5))
        slo = evaluate("v", "serving", SLO, None, None, ledger_value=over).status == "block"
        out.append(Trial("slo_breach", True, over, s, slo, ("slo_max",) if slo else ()))
        # Clean changes.
        same = Scores(dict(search.items), copy.deepcopy(search.meta), "")
        out.append(
            Trial("identical", False, 0.0, s, *_blocked(_search_decisions(search, same, required)))
        )
        keys = list(search.items)
        rng.shuffle(keys)
        shuffled = Scores({k: search.items[k] for k in keys}, copy.deepcopy(search.meta), "")
        out.append(
            Trial(
                "reordered", False, 0.0, s, *_blocked(_search_decisions(search, shuffled, required))
            )
        )
        down, up = _split(rng, noise_flips)
        noisy = Scores(_noisy(search.items, down, up, rng), copy.deepcopy(search.meta), "")
        out.append(
            Trial(
                "symmetric_noise",
                False,
                float(noise_flips),
                s,
                *_blocked(_search_decisions(search, noisy, required)),
            )
        )
    return out


def _blocked(by: list[str]) -> tuple[bool, tuple[str, ...]]:
    return bool(by), tuple(by)


def summary(trials: list[Trial]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, bool, float], list[Trial]] = {}
    for t in trials:
        size = t.size if t.kind == "drop" else 0.0
        groups.setdefault((t.kind, t.planted, size), []).append(t)
    rows = []
    for (kind, planted, size), ts in sorted(
        groups.items(), key=lambda x: (not x[0][1], x[0][0], x[0][2])
    ):
        blocked = sum(t.blocked for t in ts)
        rows.append(
            {"kind": kind, "planted": planted, "size": size, "n": len(ts), "blocked": blocked}
        )
    return rows
