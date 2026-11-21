"""Per-item scores from a module's raw result file, at a git revision or in the work tree.

The gate compares a candidate with its baseline item by item, so it needs the same items
on both sides. A suite's ``item_scores`` location (loopkit eval manifest) names the file,
the key fields, the score field and row filters. Scores are numbers or booleans; two
derived scores are supported: ``recall_at_<k>``, 1 when any gold id is in the first k
retrieved ids (the definition ontology-studio uses), and ``all_in(a,b)``, 1 when every
element of list field ``a`` is in list field ``b``.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loopkit.manifest import ItemScores


class ScoresError(RuntimeError):
    pass


@dataclass
class Scores:
    items: dict[str, float]
    meta: dict[str, Any] = field(default_factory=dict)
    source: str = ""


def read_text(repo: Path, rel: str, rev: str | None) -> str | None:
    """File text at ``rev`` (``None`` means the work tree); ``None`` when it is absent."""
    if rev is None:
        path = repo / rel
        return path.read_text(encoding="utf-8") if path.exists() else None
    proc = subprocess.run(
        ["git", "show", f"{rev}:{rel}"], cwd=repo, capture_output=True, text=True, check=False
    )
    return proc.stdout if proc.returncode == 0 else None


def score_of(row: dict[str, Any], score: str) -> float:
    if score in row:
        v = row[score]
        if isinstance(v, bool):
            return 1.0 if v else 0.0
        if isinstance(v, int | float) and not math.isnan(v):
            return float(v)
        raise ScoresError(f"score field {score!r} is not a number: {v!r}")
    sub = re.fullmatch(r"all_in\((\w+),(\w+)\)", score)
    if sub and sub.group(1) in row and sub.group(2) in row:
        return 1.0 if set(row[sub.group(1)]) <= set(row[sub.group(2)]) else 0.0
    m = re.fullmatch(r"recall_at_(\d+)", score)
    if m and "gold" in row and "retrieved" in row:
        k = int(m.group(1))
        gold = row["gold"] or []
        if not gold:
            return math.nan
        top = set(row["retrieved"][:k])
        return 1.0 if any(g in top for g in gold) else 0.0
    raise ScoresError(f"row has no score field {score!r}")


def parse(text: str, loc: ItemScores, meta_text: str | None = None) -> Scores:
    lines = [json.loads(x) for x in text.splitlines() if x.strip()]
    meta: dict[str, Any] = {}
    if lines and set(lines[0]) == {"meta"}:
        meta = dict(lines.pop(0)["meta"])
    if meta_text:
        meta.update(json.loads(meta_text))
    grouped: dict[str, list[float]] = {}
    for row in lines:
        if any(row.get(k) != v for k, v in loc.where.items()):
            continue
        missing = [k for k in loc.key if k not in row]
        if missing:
            raise ScoresError(f"row lacks key field(s) {missing}")
        key = json.dumps([row[k] for k in loc.key])
        value = score_of(row, loc.score)
        # NaN arises only from a derived score with nothing to score (a question with no
        # gold ids); such items are left out on both sides alike.
        if not math.isnan(value):
            grouped.setdefault(key, []).append(value)
    # Repeated runs of the same item (for example several timing runs) are averaged.
    items = {k: sum(v) / len(v) for k, v in sorted(grouped.items())}
    return Scores(items, meta)


def load(repo: Path, module: str, loc: ItemScores, rev: str | None) -> Scores | None:
    rel = f"{module}/{loc.file}"
    text = read_text(repo, rel, rev)
    if text is None:
        return None
    meta_text = read_text(repo, f"{module}/{loc.meta_file}", rev) if loc.meta_file else None
    out = parse(text, loc, meta_text)
    out.source = f"{rev or 'worktree'}:{rel}"
    return out


def missing_meta(scores: Scores, loc: ItemScores) -> list[str]:
    """Required metadata keys that are absent or empty, searched one level deep."""
    flat = dict(scores.meta)
    for v in scores.meta.values():
        if isinstance(v, dict):
            flat.update(v)
    return [k for k in loc.meta_required if flat.get(k) in (None, "", [])]
