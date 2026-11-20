"""MT-Bench human judgments (CC BY 4.0): pinned download, items and a stratified sample.

Each human row is one expert's pairwise vote (model_a, model_b or tie) on one question
turn. Conversations always hold four messages, so a turn-1 judgment must show only the
first exchange. The ``gpt4_pair`` split holds GPT-4's published pairwise verdicts on the
same kind of items and is kept as a reference judge.
"""

from __future__ import annotations

import hashlib
import random
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

BASE = "https://huggingface.co/datasets/lmsys/mt_bench_human_judgments/resolve/main/data/"
FILES = {
    "human": (
        "human-00000-of-00001-25f4910818759289.parquet",
        "4877bc46a40929f4082c3c79593700fb897b1d6c7f4c473032694a01322f5769",
    ),
    "gpt4_pair": (
        "gpt4_pair-00000-of-00001-c0b431264a82ddc0.parquet",
        "57068327ffb5f8fddb15fedbbfe40b26fe862da2326331e5cf64a42320a00e71",
    ),
}
LABELS = ("model_a", "tie", "model_b")


def fetch(split: str, data_dir: Path) -> Path:
    name, sha = FILES[split]
    target = data_dir / "mtbench" / name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(BASE + name, headers={"User-Agent": "voice-to-emdr/0.1"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            target.write_bytes(resp.read())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != sha:
        raise RuntimeError(f"{name}: checksum {digest[:12]} does not match the pin {sha[:12]}")
    return target


@dataclass(frozen=True)
class Item:
    """One question turn compared between two models."""

    question_id: int
    model_a: str
    model_b: str
    turn: int
    messages_a: tuple[tuple[str, str], ...]
    messages_b: tuple[tuple[str, str], ...]

    @property
    def key(self) -> str:
        return f"q{self.question_id}-t{self.turn}-{self.model_a}-vs-{self.model_b}"


def _messages(conv: list[dict[str, str]], turn: int) -> tuple[tuple[str, str], ...]:
    return tuple((m["role"], m["content"]) for m in conv[: 2 * turn])


def load(path: Path) -> tuple[dict[str, Item], list[dict[str, Any]]]:
    """Items keyed by ``Item.key`` and one vote per row (item key, judge, winner)."""
    table = pq.read_table(path).to_pylist()
    items: dict[str, Item] = {}
    votes = []
    for r in table:
        item = Item(
            int(r["question_id"]),
            r["model_a"],
            r["model_b"],
            int(r["turn"]),
            _messages(r["conversation_a"], int(r["turn"])),
            _messages(r["conversation_b"], int(r["turn"])),
        )
        items.setdefault(item.key, item)
        winner = "tie" if str(r["winner"]).startswith("tie") else r["winner"]
        votes.append({"item": item.key, "judge": r["judge"], "winner": winner})
    return items, votes


def stratified_sample(
    items: dict[str, Item], votes: list[dict[str, Any]], per_stratum: int, seed: int
) -> list[str]:
    """Sample item keys stratified by turn and by the majority human verdict."""
    by_item: dict[str, list[str]] = defaultdict(list)
    for v in votes:
        by_item[v["item"]].append(v["winner"])
    strata: dict[tuple[int, str], list[str]] = defaultdict(list)
    for key, winners in sorted(by_item.items()):
        majority = max(LABELS, key=lambda lab: (winners.count(lab), lab == "tie"))
        strata[(items[key].turn, majority)].append(key)
    rng = random.Random(seed)
    picked = []
    for stratum in sorted(strata):
        pool = strata[stratum]
        picked += rng.sample(pool, min(per_stratum, len(pool)))
    return sorted(picked)


def answer_text(messages: tuple[tuple[str, str], ...]) -> str:
    return "\n\n".join(c for role, c in messages if role == "assistant")


def gpt4_labels(path: Path) -> dict[str, str]:
    """GPT-4's published pairwise verdicts, keyed like ``Item.key`` in both model orders."""
    out: dict[str, str] = {}
    flip = {"model_a": "model_b", "model_b": "model_a", "tie": "tie"}
    for r in pq.read_table(path).to_pylist():
        winner = "tie" if str(r["winner"]).startswith("tie") else r["winner"]
        q, a, b, t = int(r["question_id"]), r["model_a"], r["model_b"], int(r["turn"])
        out[f"q{q}-t{t}-{a}-vs-{b}"] = winner
        out.setdefault(f"q{q}-t{t}-{b}-vs-{a}", flip[winner])
    return out
