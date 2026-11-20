"""SFTP-style drop of MAUDE-like pipe-delimited files with monthly deltas.

The layout imitates the FDA MAUDE files (a base file, then monthly "add" and "change"
files keyed by a report key), with synthetic content. In the Compose stack these files are
served by an SFTP container; tests and the RL environment read the same directory.
A change file can correct a field of a report that appeared in an earlier file, so a
client that only appends gets the final state wrong.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from enterprise_sandbox.world import World

COLUMNS = [
    "MDR_REPORT_KEY",
    "REPORT_NUMBER",
    "DATE_RECEIVED",
    "PRODUCT_CODE",
    "BRAND_NAME",
    "LOT_NUMBER",
    "EVENT_TYPE",
]


def _line(key: int, e: dict[str, Any]) -> str:
    return "|".join(
        [
            str(key),
            e["report_number"],
            e["date_received"].replace("-", ""),
            e["product_code"],
            e["brand_name"],
            e["lot_number"],
            e["event_type"],
        ]
    )


def write_drop(
    world: World, folder: Path, *, months: int = 2, seed: int | None = None
) -> dict[str, Any]:
    """Write base, add and change files; return the expected final state by report key."""
    rng = random.Random(world.seed if seed is None else seed)
    folder.mkdir(parents=True, exist_ok=True)
    events = list(world.events)
    n_base = len(events) // 2
    keys = {e["report_number"]: 100000 + i for i, e in enumerate(events)}
    final = {keys[e["report_number"]]: dict(e) for e in events[:n_base]}
    header = "|".join(COLUMNS)
    (folder / "mdrfoi_base.txt").write_text(
        header
        + "\n"
        + "\n".join(_line(keys[e["report_number"]], e) for e in events[:n_base])
        + "\n"
    )
    rest = events[n_base:]
    per_month = max(1, len(rest) // months)
    for m in range(months):
        chunk = (
            rest[m * per_month : (m + 1) * per_month] if m < months - 1 else rest[m * per_month :]
        )
        stamp = f"2026{m + 9:02d}"
        (folder / f"mdrfoiadd_{stamp}.txt").write_text(
            header + "\n" + "\n".join(_line(keys[e["report_number"]], e) for e in chunk) + "\n"
        )
        for e in chunk:
            final[keys[e["report_number"]]] = dict(e)
        changed = rng.sample(sorted(final), min(3, len(final)))
        lines = []
        for k in changed:
            corrected = dict(final[k])
            corrected["lot_number"] = corrected["lot_number"] + "R"
            final[k] = corrected
            lines.append(_line(k, corrected))
        (folder / f"mdrfoichange_{stamp}.txt").write_text(header + "\n" + "\n".join(lines) + "\n")
    return {
        str(k): {
            "report_number": v["report_number"],
            "lot_number": v["lot_number"],
            "product_code": v["product_code"],
        }
        for k, v in final.items()
    }


def parse(path: Path) -> list[dict[str, str]]:
    lines = path.read_text().splitlines()
    cols = lines[0].split("|")
    return [dict(zip(cols, ln.split("|"), strict=True)) for ln in lines[1:] if ln.strip()]
