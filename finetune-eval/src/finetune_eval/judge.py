"""LLM-as-judge validation against MT-Bench human judgments.

Protocol: each pinned judge sees each sampled item twice, with the answers in both
orders (AB and BA), in three runs at temperature 0 with different seeds. A verdict that
flips with the order is recorded as a tie, as in MT-Bench's own GPT-4 pairwise data.
Agreement with the human votes is measured with Gwet's AC2 and Krippendorff's alpha on
the ordinal scale (A preferred, tie, B preferred), with unit-bootstrap intervals; position,
length and format bias probes and judge-to-judge error dependence come from the same runs.

The judge prompt is written for this project; its structure follows the published MT-Bench
pairwise judge setup (Zheng et al., 2023) without copying its text.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from finetune_eval.mtbench import Item, answer_text
from loopkit.agreement import agreement_ci, gwet_ac, krippendorff_alpha

SYSTEM = (
    "You are an impartial judge. Compare two AI assistants' answers to the user's question "
    "and decide which one is better: more helpful, accurate, relevant and complete. Do not let "
    "the order of the answers, their length or the assistants' names influence you. If they "
    "are equally good, answer tie."
)
SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string", "enum": ["A", "B", "tie"]}},
    "required": ["verdict"],
}
SCALE = {"model_a": -1, "tie": 0, "model_b": 1}
RUBRIC_HASH = hashlib.sha256((SYSTEM + json.dumps(SCHEMA, sort_keys=True)).encode()).hexdigest()


def render(item: Item, swap: bool) -> list[dict[str, str]]:
    first, second = (
        (item.messages_b, item.messages_a) if swap else (item.messages_a, item.messages_b)
    )
    questions = [c for role, c in first if role == "user"]
    parts = []
    for i, q in enumerate(questions, 1):
        parts.append(f"User question {i}:\n{q}")
    parts.append("Assistant A:\n" + "\n---\n".join(c for r, c in first if r == "assistant"))
    parts.append("Assistant B:\n" + "\n---\n".join(c for r, c in second if r == "assistant"))
    if item.turn == 2:
        parts.append(
            "Judge the answers to the second question, using the first exchange as context."
        )
    parts.append('Reply with JSON: {"verdict": "A"} or {"verdict": "B"} or {"verdict": "tie"}.')
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}]


def parse_verdict(text: str) -> str | None:
    try:
        v = json.loads(text).get("verdict")
    except (json.JSONDecodeError, AttributeError):
        m = re.search(r'"?verdict"?\s*:\s*"?(A|B|tie)"?', text)
        v = m.group(1) if m else None
    return v if v in ("A", "B", "tie") else None


def to_winner(verdict: str | None, swap: bool) -> str | None:
    if verdict is None:
        return None
    if verdict == "tie":
        return "tie"
    first_is_a = not swap
    picked_first = verdict == "A"
    return "model_a" if picked_first == first_is_a else "model_b"


def reconcile(ab: str | None, ba: str | None) -> str:
    """An order-dependent or missing verdict counts as a tie."""
    if ab is None or ba is None or ab != ba:
        return "tie"
    return ab


def run_judge(
    chat: Callable[..., Any],
    items: list[Item],
    seeds: list[int],
    on_row: Callable[[dict[str, Any]], None],
) -> None:
    for seed in seeds:
        for item in items:
            for swap in (False, True):
                res = chat(render(item, swap), seed=seed)
                verdict = parse_verdict(res.text)
                on_row(
                    {
                        "item": item.key,
                        "seed": seed,
                        "swap": swap,
                        "verdict": verdict,
                        "winner": to_winner(verdict, swap),
                        "cached": res.cached,
                        "seconds": res.seconds,
                        "input_tokens": res.input_tokens,
                        "output_tokens": res.output_tokens,
                    }
                )


@dataclass
class JudgeLabels:
    judge: str
    final: dict[tuple[str, int], str]  # (item, seed) -> reconciled winner
    raw: dict[tuple[str, int, bool], str | None]


def labels_from_rows(judge: str, rows: list[dict[str, Any]]) -> JudgeLabels:
    raw = {(r["item"], r["seed"], r["swap"]): r["winner"] for r in rows}
    final = {}
    for (item, seed, swap), _ in raw.items():
        if not swap:
            final[(item, seed)] = reconcile(
                raw.get((item, seed, False)), raw.get((item, seed, True))
            )
    return JudgeLabels(judge, final, raw)


def agreement_table(labels: dict[str, str], votes: list[dict[str, Any]]) -> list[list[int]]:
    """Units are human votes; each unit has the human label and the judge's label."""
    table = []
    for v in votes:
        if v["item"] in labels:
            table.append([SCALE[v["winner"]], SCALE[labels[v["item"]]]])
    return table


def agreement(labels: dict[str, str], votes: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    table = agreement_table(labels, votes)
    cats = [-1, 0, 1]
    ac2 = agreement_ci(
        table,
        lambda t: gwet_ac(t, cats, "quadratic"),
        seed=seed,
        method_name="Gwet AC2 (quadratic weights)",
    )
    alpha = agreement_ci(
        table,
        lambda t: krippendorff_alpha(t, "ordinal", cats),
        seed=seed,
        method_name="Krippendorff alpha (ordinal)",
    )
    exact = float(np.mean([a == b for a, b in table])) if table else float("nan")
    return {"n_votes": len(table), "ac2": ac2, "alpha": alpha, "exact": exact}


def position_bias(j: JudgeLabels) -> dict[str, float]:
    """Share of order-dependent verdicts, and how often the first-shown answer wins."""
    flips = total = first = decided = 0
    for (item, seed, swap), winner in j.raw.items():
        if swap:
            continue
        ab, ba = winner, j.raw.get((item, seed, True))
        total += 1
        flips += int(ab != ba)
        for w, sw in ((ab, False), (ba, True)):
            if w in ("model_a", "model_b"):
                decided += 1
                shown_first = "model_b" if sw else "model_a"
                first += int(w == shown_first)
    return {
        "flip_rate": flips / total if total else float("nan"),
        "first_position_win_rate": first / decided if decided else float("nan"),
    }


def judged_answer(messages: tuple[tuple[str, str], ...]) -> str:
    """The answer under judgment: the last assistant message of the shown exchange."""
    return messages[-1][1] if messages and messages[-1][0] == "assistant" else answer_text(messages)


def longer_values(labels: dict[str, str], items: dict[str, Item]) -> list[bool]:
    """For decided verdicts on items whose judged answers differ in length: did the longer win?"""
    out = []
    for key, winner in labels.items():
        if winner == "tie":
            continue
        la = len(judged_answer(items[key].messages_a))
        lb = len(judged_answer(items[key].messages_b))
        if la != lb:
            out.append((winner == "model_a") == (la > lb))
    return out


def longer_win_rate(labels: dict[str, str], items: dict[str, Item]) -> tuple[float, int]:
    vals = longer_values(labels, items)
    return (float(np.mean(vals)) if vals else float("nan")), len(vals)


_FORMAT = re.compile(r"(^\s*[-*]\s|^\s*\d+\.\s|\*\*|^#+\s)", re.M)


def formatted_win_rate(labels: dict[str, str], items: dict[str, Item]) -> tuple[float, int]:
    """Among decided verdicts where exactly one answer uses markdown lists, bold or headings."""
    wins = n = 0
    for key, winner in labels.items():
        if winner == "tie":
            continue
        fa = bool(_FORMAT.search(judged_answer(items[key].messages_a)))
        fb = bool(_FORMAT.search(judged_answer(items[key].messages_b)))
        if fa == fb:
            continue
        n += 1
        wins += int((winner == "model_a") == fa)
    return (wins / n if n else float("nan")), n


def human_majority(votes: list[dict[str, Any]], keys: set[str]) -> dict[str, str]:
    by: dict[str, list[str]] = defaultdict(list)
    for v in votes:
        if v["item"] in keys:
            by[v["item"]].append(v["winner"])
    out = {}
    for k, ws in by.items():
        counts = {lab: ws.count(lab) for lab in SCALE}
        best = max(counts.values())
        tops = [lab for lab, c in counts.items() if c == best]
        out[k] = tops[0] if len(tops) == 1 else "tie"
    return out


def error_dependence(a: dict[str, str], b: dict[str, str], truth: dict[str, str]) -> dict[str, Any]:
    """Correlation of two judges' errors against the human majority, and the effective
    number of independent judges for a panel of two (Kish design effect)."""
    keys = sorted(set(a) & set(b) & set(truth))
    ea = np.array([a[k] != truth[k] for k in keys], dtype=float)
    eb = np.array([b[k] != truth[k] for k in keys], dtype=float)
    degenerate = ea.std() == 0 or eb.std() == 0
    rho = float("nan") if degenerate else float(np.corrcoef(ea, eb)[0, 1])
    n_eff = 2 / (1 + rho) if not np.isnan(rho) else float("nan")
    both = float(np.mean(ea * eb)) if keys else float("nan")
    return {
        "error_correlation": rho,
        "effective_judges": n_eff,
        "both_wrong_rate": both,
        "n_items": len(keys),
    }
