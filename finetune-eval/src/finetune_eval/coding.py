"""IMDRF device-problem coding: data, prompts, scoring and serving configurations.

Each example is an openFDA report from the test period (2025 Q1 partition) with a scrubbed
narrative, silver gold codes (the report's FDA device problem terms mapped to IMDRF Annex A
codes) and twenty candidate codes from ontology-studio's hybrid code suggestion, read from
a pinned artifact. A model picks one to three codes from the candidates.

Scores: exact micro-F1 over codes; hierarchical micro-F1, where predicted and gold sets are
each extended with their ancestor codes before counting (so a parent or sibling earns
partial credit through the shared ancestors); macro-F1 over gold codes; the share of
invalid codes (not in the ontology). Gold codes outside the candidate list cap what any
candidate-choosing system can reach; that ceiling is reported too.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from loopkit.stats import Interval, paired_bootstrap_metric
from mdrkit.terminology import Term, ancestors

DESCRIPTION = "Description of Event or Problem"
SYSTEM = (
    "You assign IMDRF medical device problem codes (Annex A) to complaint narratives about "
    "medical devices. Choose one to three codes from the candidate list that best describe the "
    "device problem in the narrative. Use only codes from the list."
)


@dataclass(frozen=True)
class Example:
    report_number: str
    narrative: str
    gold: tuple[str, ...]
    candidates: tuple[str, ...]


def load_examples(candidates: Path, processed: Sequence[Path]) -> list[Example]:
    wanted: dict[str, dict[str, Any]] = {}
    for line in candidates.read_text().splitlines():
        rec = json.loads(line)
        wanted[rec["report_number"]] = rec
    texts: dict[str, str] = {}
    for path in processed:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                if rec["report_number"] in wanted:
                    t = [x["text"] for x in rec["mdr_text"] if x["text_type_code"] == DESCRIPTION]
                    if t:
                        texts[rec["report_number"]] = t[0][:1500]
    out = []
    for num, rec in wanted.items():
        if num in texts:
            out.append(Example(num, texts[num], tuple(rec["gold"]), tuple(rec["candidates"])))
    return sorted(out, key=lambda e: e.report_number)


def scoring_examples(candidates: Path, report_numbers: Sequence[str]) -> list[Example]:
    """Gold and candidate codes for scoring, without narratives (scores need no text)."""
    want = set(report_numbers)
    # Keyed by report number, the last record winning, exactly as in load_examples.
    out: dict[str, Example] = {}
    for line in candidates.read_text().splitlines():
        rec = json.loads(line)
        if rec["report_number"] in want:
            out[rec["report_number"]] = Example(
                rec["report_number"], "", tuple(rec["gold"]), tuple(rec["candidates"])
            )
    return sorted(out.values(), key=lambda e: e.report_number)


def known_codes(ontology_ids: Path) -> set[str]:
    """Concept ids of a pinned ontology-studio release (identifiers only, no labels)."""
    return set(json.loads(ontology_ids.read_text())["concepts"])


def artifact_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def schema(candidates: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "codes": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "items": {"type": "string", "enum": list(candidates)},
            }
        },
        "required": ["codes"],
    }


def prompt(ex: Example, terms: dict[str, Term]) -> list[dict[str, str]]:
    lines = [f"{c}: {terms[c].label}" if c in terms else c for c in ex.candidates]
    user = (
        f"Narrative:\n{ex.narrative}\n\nCandidate codes:\n"
        + "\n".join(lines)
        + '\n\nReply with JSON: {"codes": ["<code>", ...]}'
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def parse_codes(text: str) -> list[str] | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    codes = data.get("codes") if isinstance(data, dict) else None
    if not isinstance(codes, list):
        return None
    return [str(c).strip().upper() for c in codes if isinstance(c, str)][:3]


def _augment(codes: Sequence[str], known: set[str]) -> set[str]:
    out = set()
    for c in codes:
        if c in known:
            out.add(c)
            out.update(ancestors(c, known))
    return out


@dataclass
class Scores:
    exact_f1: float
    hier_f1: float
    macro_f1: float
    invalid_rate: float
    n: int


def score(
    preds: Sequence[Sequence[str]], golds: Sequence[Sequence[str]], known: set[str]
) -> Scores:
    tp = fp = fn = htp = hfp = hfn = 0
    invalid = total = 0
    per_code: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for p, g in zip(preds, golds, strict=True):
        total += len(p)
        invalid += sum(1 for c in p if c not in known)
        ps, gs = {c for c in p if c in known}, set(g)
        tp += len(ps & gs)
        fp += len(ps - gs)
        fn += len(gs - ps)
        hp, hg = _augment(list(ps), known), _augment(list(gs), known)
        htp += len(hp & hg)
        hfp += len(hp - hg)
        hfn += len(hg - hp)
        for c in gs:
            per_code[c][0] += int(c in ps)
            per_code[c][2] += int(c not in ps)
        for c in ps - gs:
            per_code[c][1] += 1

    def f1(a: int, b: int, c: int) -> float:
        return 2 * a / (2 * a + b + c) if (2 * a + b + c) else 0.0

    macro = [f1(*v) for k, v in per_code.items() if v[0] + v[2] > 0]
    return Scores(
        f1(tp, fp, fn),
        f1(htp, hfp, hfn),
        float(np.mean(macro)) if macro else 0.0,
        invalid / total if total else 0.0,
        len(golds),
    )


def metric_ci(
    preds: Sequence[Sequence[str]],
    golds: Sequence[Sequence[str]],
    known: set[str],
    field: str,
    seed: int,
) -> Interval:
    def fn(idx: np.ndarray) -> float:
        s = score([preds[i] for i in idx], [golds[i] for i in idx], known)
        return float(getattr(s, field))

    res = paired_bootstrap_metric(len(golds), fn, seed=seed)
    return Interval(
        res.interval.estimate,
        res.interval.low,
        res.interval.high,
        f"percentile bootstrap over reports ({field})",
        len(golds),
        n_resamples=res.interval.n_resamples,
        seed=seed,
    )


def diff_ci(
    a: Sequence[Sequence[str]],
    b: Sequence[Sequence[str]],
    golds: Sequence[Sequence[str]],
    known: set[str],
    field: str,
    seed: int,
) -> tuple[Interval, float]:
    def fn(idx: np.ndarray) -> float:
        g = [golds[i] for i in idx]
        return float(
            getattr(score([a[i] for i in idx], g, known), field)
            - getattr(score([b[i] for i in idx], g, known), field)
        )

    res = paired_bootstrap_metric(len(golds), fn, seed=seed)
    return res.interval, res.p_value


def candidate_ceiling(examples: Sequence[Example]) -> float:
    """Share of gold codes that appear in the candidate list."""
    hit = total = 0
    for ex in examples:
        total += len(ex.gold)
        hit += sum(1 for g in ex.gold if g in ex.candidates)
    return hit / total if total else 0.0


def run_config(
    chat: Callable[..., Any], examples: Sequence[Example], terms: dict[str, Term], structured: bool
) -> list[dict[str, Any]]:
    rows = []
    for ex in examples:
        res = chat(prompt(ex, terms), json_schema=schema(ex.candidates) if structured else None)
        codes = parse_codes(res.text)
        rows.append(
            {
                "report_number": ex.report_number,
                "pred": codes or [],
                "parse_ok": codes is not None,
                "seconds": res.seconds,
                "input_tokens": res.input_tokens,
                "output_tokens": res.output_tokens,
                "cached": res.cached,
            }
        )
    return rows
