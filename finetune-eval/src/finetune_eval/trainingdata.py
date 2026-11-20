"""Training data for SFT, the reward model, DPO and GRPO, and the CAFT concept check.

Only the training period is used: openFDA partitions received in 2023 (Q2 and Q4 parts),
never the 2025 test partition. SFT examples pair the coding prompt with the silver codes.
Preference pairs set the silver codes against a near miss: one gold code replaced by a
sibling (same parent) or, failing that, its parent, so the rejected answer is close in the
ontology. The preference audit runs on these pairs before any training.

The CAFT check asks whether a spurious concept really predicts codes in the training
period before any ablation is attempted: here, manufacturer identity.
"""

from __future__ import annotations

import gzip
import json
import random
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from finetune_eval import coding
from finetune_eval.prefaudit import Pair
from mdrkit.terminology import Term, parent_of

SEED = 20261120


def answer(codes: Sequence[str]) -> str:
    return json.dumps({"codes": list(codes)})


def near_miss(code: str, known: set[str], rng: random.Random) -> str | None:
    parent = parent_of(code, known)
    if parent is not None:
        siblings = sorted(c for c in known if c != code and parent_of(c, known) == parent)
        if siblings:
            return rng.choice(siblings)
        return parent
    return None


def sft_records(examples: Sequence[coding.Example], terms: dict[str, Term]) -> list[dict[str, Any]]:
    out = []
    for ex in examples:
        msgs = coding.prompt(ex, terms)
        gold = [g for g in ex.gold if g in ex.candidates] or list(ex.gold)
        out.append(
            {
                "messages": [*msgs, {"role": "assistant", "content": answer(gold)}],
                "report_number": ex.report_number,
            }
        )
    return out


def preference_pairs(
    examples: Sequence[coding.Example], terms: dict[str, Term], seed: int = SEED
) -> list[Pair]:
    rng = random.Random(seed)
    known = set(terms)
    pairs = []
    for ex in examples:
        gold = sorted(ex.gold)
        target = rng.choice(gold)
        miss = near_miss(target, known, rng)
        if miss is None or miss in gold:
            continue
        rejected = sorted([*(g for g in gold if g != target), miss])
        prompt = coding.prompt(ex, terms)[1]["content"]
        pairs.append(Pair(prompt, answer(gold), answer(rejected)))
    return pairs


def manufacturer_signal(
    paths: Sequence[Path], code_of_term: dict[str, str], seed: int = SEED
) -> dict[str, Any]:
    """How well does manufacturer identity alone predict a report's first device-problem code?

    Fits the most frequent code per manufacturer on a seeded 80% of training reports and
    scores top-1 accuracy on the other 20%, against the overall most frequent code.
    """
    rows = []
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                codes = [code_of_term.get(p.lower()) for p in rec["product_problems"]]
                makers = [d.get("manufacturer") for d in rec["devices"] if d.get("manufacturer")]
                if codes and codes[0] and makers:
                    rows.append((makers[0].strip().upper(), codes[0]))
    rng = random.Random(seed)
    rng.shuffle(rows)
    cut = int(len(rows) * 0.8)
    train, held = rows[:cut], rows[cut:]
    per_maker: dict[str, Counter[str]] = defaultdict(Counter)
    for maker, code in train:
        per_maker[maker][code] += 1
    overall = Counter(code for _, code in train).most_common(1)[0][0]
    hits_maker = sum(
        1
        for m, c in held
        if (per_maker[m].most_common(1)[0][0] if m in per_maker else overall) == c
    )
    hits_base = sum(1 for _, c in held if c == overall)
    return {
        "n_train": len(train),
        "n_held": len(held),
        "manufacturers": len(per_maker),
        "acc_manufacturer": hits_maker / len(held) if held else 0.0,
        "acc_majority": hits_base / len(held) if held else 0.0,
        "majority_code": overall,
        "hits": [
            int((per_maker[m].most_common(1)[0][0] if m in per_maker else overall) == c)
            for m, c in held
        ],
        "hits_base": [int(c == overall) for _, c in held],
    }


def write_jsonl(path: Path, records: Sequence[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for r in records:
            fh.write(json.dumps(r if isinstance(r, dict) else r.__dict__, sort_keys=True) + "\n")
