"""Resumable item loops: results are appended one by one and finished items are skipped."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")


def load_results(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    done: dict[str, dict[str, Any]] = {}
    for line in path.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            done[rec["item_key"]] = rec
    return done


def run_items[T](
    items: Iterable[T],
    key: Callable[[T], str],
    fn: Callable[[T], dict[str, Any]],
    out: Path,
    *,
    on_item: Callable[[int, dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Apply ``fn`` to every item not already in ``out`` and append each result at once.

    Returns the results for ``items`` in their order, old and new alike.
    """
    done = load_results(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    results = []
    with out.open("a", encoding="utf-8") as fh:
        for i, item in enumerate(items):
            k = key(item)
            if k not in done:
                rec = {"item_key": k, **fn(item)}
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
                done[k] = rec
                if on_item is not None:
                    on_item(i, rec)
            results.append(done[k])
    return results
