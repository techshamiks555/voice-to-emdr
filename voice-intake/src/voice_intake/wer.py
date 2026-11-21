"""Word error rate and critical-token accuracy.

WER = (substitutions + deletions + insertions) / reference words, from a word-level edit
distance after the same normalisation of both sides (lowercase, punctuation removed,
spoken digits and letters joined into tokens). Corpus WER divides total edits by total
reference words; its interval resamples utterances.

Identifiers (lot, serial, model numbers, dates) decide whether a report reaches the
right device, and WER hides them: one wrong digit in a lot number is one word in a long
call. Critical-token accuracy scores each identifier on its own: it counts as right only
when the normalised identifier appears intact in the normalised hypothesis.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from loopkit.stats import Interval, bootstrap_ci, wilson_interval

DIGITS = {
    "zero": "0",
    "oh": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}


def normalise(text: str) -> list[str]:
    """Lowercase, drop punctuation except inside identifiers, split into words."""
    text = text.lower().replace("-", " ").replace("/", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    return text.split()


def compact(text: str) -> str:
    """Identifier form: spoken digits become digits and spaces go, so "L 4 2",
    "l four two" and "L42" all become "l42"."""
    out = []
    for w in normalise(text):
        out.append(DIGITS.get(w, w))
    return "".join(out)


@dataclass(frozen=True)
class Edits:
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    @property
    def wer(self) -> float:
        return self.errors / self.reference_words if self.reference_words else float("nan")


def edits(reference: Sequence[str], hypothesis: Sequence[str]) -> Edits:
    """Minimum edit alignment with substitution, deletion and insertion counts."""
    n, m = len(reference), len(hypothesis)
    # cost, substitutions, deletions, insertions for each prefix pair
    prev = [(j, 0, 0, j) for j in range(m + 1)]
    for i in range(1, n + 1):
        cur = [(i, 0, i, 0)]
        for j in range(1, m + 1):
            if reference[i - 1] == hypothesis[j - 1]:
                cur.append(prev[j - 1])
                continue
            sub = prev[j - 1]
            dele = prev[j]
            ins = cur[j - 1]
            best = min(
                (sub[0] + 1, sub[1] + 1, sub[2], sub[3]),
                (dele[0] + 1, dele[1], dele[2] + 1, dele[3]),
                (ins[0] + 1, ins[1], ins[2], ins[3] + 1),
            )
            cur.append(best)
        prev = cur
    _, s, d, ins_n = prev[m]
    return Edits(s, d, ins_n, n)


def utterance_edits(reference: str, hypothesis: str) -> Edits:
    return edits(normalise(reference), normalise(hypothesis))


def corpus_wer(pairs: Sequence[tuple[str, str]], seed: int) -> tuple[float, Interval]:
    """Corpus WER with a bootstrap interval over utterances (ratio of sums)."""
    es = [utterance_edits(r, h) for r, h in pairs]
    errors = np.array([e.errors for e in es], dtype=float)
    words = np.array([e.reference_words for e in es], dtype=float)
    point = float(errors.sum() / words.sum())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(es), size=(10_000, len(es)))
    boot = errors[idx].sum(axis=1) / words[idx].sum(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    iv = Interval(
        point,
        float(lo),
        float(hi),
        "utterance bootstrap of corpus WER",
        len(es),
        0.05,
        10_000,
        seed,
    )
    return point, iv


def identifier_found(identifier: str, hypothesis: str) -> bool:
    """True when a run of whole words in the hypothesis spells exactly the identifier.

    "L 4 4 7 1", "l four four seven one" and "L4471" match L4471; "lot 14471" and
    "serial 44712" do not, because the run must start and end on word boundaries.
    """
    want = compact(identifier)
    words = [DIGITS.get(w, w) for w in normalise(hypothesis)]
    for i in range(len(words)):
        joined = ""
        for w in words[i:]:
            joined += w
            if joined == want:
                return True
            if len(joined) >= len(want) or not want.startswith(joined):
                break
    return False


def critical_token_accuracy(items: Sequence[tuple[str, str]]) -> Interval:
    """Share of identifiers that appear intact in their hypothesis, with a Wilson interval."""
    hits = sum(identifier_found(ident, hyp) for ident, hyp in items)
    return wilson_interval(hits, len(items))


def mean_with_interval(values: Sequence[float], seed: int) -> Interval:
    return bootstrap_ci(np.asarray(values, dtype=float), seed=seed)
