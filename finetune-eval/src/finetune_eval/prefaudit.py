"""Preference-data audit: the label a preference dataset should carry before training.

For a list of pairs (prompt, chosen, rejected, optional shown-first flag) it reports:
length bias (how often the chosen answer is longer, and how well "pick the longer one"
predicts the label), position bias (how often the first-shown answer is chosen), format
bias (lists, bold, headings, links, emoji, affirmative openings), near-duplicate pairs
(chosen and rejected almost the same text, so the label is ambiguous), duplicate prompts,
refusal skew and language mix. Every rate carries a seeded bootstrap interval. Effects are
reported as found, including small or null ones.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from loopkit.stats import Interval, bootstrap_ci, wilson_interval

FEATURES: dict[str, re.Pattern[str]] = {
    "list": re.compile(r"^\s*([-*+]|\d+[.)])\s", re.M),
    "bold": re.compile(r"\*\*[^*]+\*\*|__[^_]+__"),
    "heading": re.compile(r"^\s*#{1,6}\s", re.M),
    "link": re.compile(r"https?://|\[[^\]]+\]\([^)]+\)"),
    "emoji": re.compile("[\U0001f300-\U0001faff\u2600-\u27bf]"),
    "affirmative_opening": re.compile(
        r"^\s*(sure|certainly|of course|absolutely|great question)", re.I
    ),
}
REFUSAL = re.compile(r"\b(i can(?:no|')t|i am unable|i'm unable|i won't|as an ai)\b", re.I)


@dataclass(frozen=True)
class Pair:
    prompt: str
    chosen: str
    rejected: str
    chosen_shown_first: bool | None = None


@dataclass
class Audit:
    n: int
    rates: dict[str, Interval] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "counts": self.counts,
            "notes": self.notes,
            "rates": {
                k: {
                    "estimate": v.estimate,
                    "low": v.low,
                    "high": v.high,
                    "n": v.n,
                    "method": v.method,
                }
                for k, v in self.rates.items()
            },
        }


def _rate(values: list[float], seed: int) -> Interval | None:
    """Share with an interval: Wilson for 0/1 values (a percentile bootstrap collapses to
    a point when every value agrees or n is tiny), the bootstrap otherwise."""
    if not values:
        return None
    if all(v in (0.0, 1.0) for v in values):
        return wilson_interval(int(sum(values)), len(values))
    return bootstrap_ci(np.asarray(values, dtype=float), seed=seed)


def _non_latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if ord(c) > 0x024F) / len(letters)


def audit(pairs: list[Pair], seed: int = 20261120) -> Audit:
    a = Audit(n=len(pairs))
    if not pairs:
        a.notes.append("no pairs")
        return a
    longer = [
        float(len(p.chosen) > len(p.rejected)) for p in pairs if len(p.chosen) != len(p.rejected)
    ]
    a.counts["pairs_with_length_difference"] = len(longer)
    if (r := _rate(longer, seed)) is not None:
        a.rates["chosen_is_longer"] = r
    rel = [(len(p.chosen) - len(p.rejected)) / max(1, len(p.rejected)) for p in pairs]
    a.rates["relative_length_difference"] = bootstrap_ci(
        np.asarray(rel), seed=seed, statistic=np.median
    )
    shown = [float(p.chosen_shown_first) for p in pairs if p.chosen_shown_first is not None]
    if (r := _rate(shown, seed)) is not None:
        a.rates["chosen_shown_first"] = r
    for name, rx in FEATURES.items():
        vals = []
        for p in pairs:
            fc, fr = bool(rx.search(p.chosen)), bool(rx.search(p.rejected))
            if fc != fr:
                vals.append(float(fc))
        a.counts[f"pairs_where_only_one_has_{name}"] = len(vals)
        if (r := _rate(vals, seed)) is not None:
            a.rates[f"chosen_has_{name}_when_only_one_does"] = r
    sims = [
        difflib.SequenceMatcher(None, p.chosen, p.rejected, autojunk=False).quick_ratio()
        for p in pairs
    ]
    a.rates["near_duplicate_pair"] = bootstrap_ci(
        np.asarray([float(s > 0.9) for s in sims]), seed=seed
    )
    prompts = Counter(" ".join(p.prompt.lower().split()) for p in pairs)
    a.counts["duplicate_prompts"] = sum(c - 1 for c in prompts.values() if c > 1)
    refusal = [
        float(bool(REFUSAL.search(p.chosen))) - float(bool(REFUSAL.search(p.rejected)))
        for p in pairs
    ]
    a.rates["refusal_skew_chosen_minus_rejected"] = bootstrap_ci(np.asarray(refusal), seed=seed)
    a.rates["non_latin_text"] = bootstrap_ci(
        np.asarray([float(_non_latin_share(p.prompt + p.chosen) > 0.3) for p in pairs]), seed=seed
    )
    return a


def card(name: str, a: Audit, source: str) -> str:
    lines = [
        f"# Preference data audit: {name}",
        "",
        f"Source: {source}",
        f"Pairs: {a.n}",
        "",
        "| Measure | Estimate | 95% interval | n |",
        "| --- | --- | --- | --- |",
    ]
    for k, v in a.rates.items():
        lines.append(f"| {k} | {v.estimate:.4f} | [{v.low:.4f}, {v.high:.4f}] | {v.n} |")
    lines += ["", "| Count | Value |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in a.counts.items()]
    if a.notes:
        lines += ["", *[f"- {n}" for n in a.notes]]
    return "\n".join(lines) + "\n"
