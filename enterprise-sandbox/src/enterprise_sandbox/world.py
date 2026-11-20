"""A seeded, synthetic enterprise: complaints, device events, file drops and quality records.

Everything here is synthetic and labelled so. Complaints come from mdrkit's seeded
scenario cards (fictional brands and identifiers, real FDA product codes). The quality
database deliberately has terse, undocumented table and column names, as legacy systems do.
"""

from __future__ import annotations

import datetime as dt
import random
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mdrkit.risk_table import load_table
from mdrkit.synthetic import ScenarioCard, generate_cards

QUALITY_SCHEMA = """
CREATE TABLE cmp_hdr (cmp_no TEXT PRIMARY KEY, rcv_dt TEXT NOT NULL, prd_cd TEXT NOT NULL,
                      brnd TEXT, lot TEXT, sn TEXT, evt_txt TEXT, stat TEXT NOT NULL,
                      src_sys TEXT NOT NULL, ext_ref TEXT, syn INTEGER NOT NULL DEFAULT 1);
CREATE TABLE capa (capa_no TEXT PRIMARY KEY, opn_dt TEXT NOT NULL, prd_cd TEXT NOT NULL,
                   lot TEXT, rmd_act TEXT, rmd_typ TEXT, stat TEXT NOT NULL);
CREATE TABLE capa_lnk (cmp_no TEXT NOT NULL REFERENCES cmp_hdr(cmp_no),
                       capa_no TEXT NOT NULL REFERENCES capa(capa_no),
                       lnk_dt TEXT NOT NULL, PRIMARY KEY (cmp_no, capa_no));
CREATE TABLE aud_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL,
                      act TEXT NOT NULL, tbl TEXT NOT NULL, row_key TEXT NOT NULL, detail TEXT);
CREATE TRIGGER aud_log_no_update BEFORE UPDATE ON aud_log
  BEGIN SELECT RAISE(ABORT, 'aud_log is append-only'); END;
CREATE TRIGGER aud_log_no_delete BEFORE DELETE ON aud_log
  BEGIN SELECT RAISE(ABORT, 'aud_log is append-only'); END;
"""


@dataclass
class World:
    seed: int
    cards: list[ScenarioCard]
    events: list[dict[str, Any]]
    capas: list[dict[str, Any]]
    soap_complaints: list[dict[str, Any]]

    @property
    def synthetic(self) -> bool:
        return True


def build_world(seed: int = 7, n_complaints: int = 60) -> World:
    table = load_table()
    cards = generate_cards(n_complaints, seed, table)
    rng = random.Random(seed)
    events = []
    for i, c in enumerate(cards):
        # Reports arrive in weekly batches, as legacy intake often does, so many share a
        # received date; that is where the broken cursor drops events.
        received = dt.date.fromisoformat(c.event_date) + dt.timedelta(days=rng.randint(1, 9))
        received -= dt.timedelta(days=received.weekday())
        events.append(
            {
                "report_number": f"SYN-{seed:02d}-{i + 1:05d}",
                "date_received": received.isoformat(),
                "product_code": c.product_code,
                "brand_name": c.brand_name,
                "lot_number": c.lot_number,
                "event_type": "Death"
                if c.harm == "death"
                else ("Injury" if c.harm != "none" else "Malfunction"),
                "synthetic": True,
            }
        )
    events.sort(key=lambda e: (e["date_received"], e["report_number"]))
    capas = []
    for i, c in enumerate(cards):
        if c.remedial_action_recorded:
            capas.append(
                {
                    "capa_no": f"CAPA-{seed:02d}-{i + 1:04d}",
                    "opn_dt": c.aware_at[:10],
                    "prd_cd": c.product_code,
                    "lot": c.lot_number,
                    "rmd_act": "field correction issued for affected lot",
                    "rmd_typ": "correction",
                    "stat": "OPEN",
                }
            )
    soap = [
        {
            "complaint_id": f"CMP-{seed:02d}-{i + 1:04d}",
            "received": c.aware_at,
            "product_code": c.product_code,
            "brand": c.brand_name,
            "lot": c.lot_number,
            "serial": c.serial_number,
            "summary": f"Synthetic complaint: {c.common_name} event",
            "card_id": c.card_id,
            "synthetic": True,
        }
        for i, c in enumerate(cards)
    ]
    return World(seed, cards, events, capas, soap)


def init_quality_db(path: Path, world: World, *, preload: int = 0) -> None:
    """Create the quality database with CAPA records and optionally some complaints."""
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(QUALITY_SCHEMA)
    for c in world.capas:
        con.execute(
            "INSERT INTO capa VALUES (:capa_no, :opn_dt, :prd_cd, :lot, :rmd_act, :rmd_typ, :stat)",
            c,
        )
    for s in world.soap_complaints[:preload]:
        con.execute(
            "INSERT INTO cmp_hdr (cmp_no, rcv_dt, prd_cd, brnd, lot, sn, evt_txt, stat,"
            " src_sys, ext_ref) VALUES (?, ?, ?, ?, ?, ?, ?, 'NEW', 'SOAP', NULL)",
            (
                s["complaint_id"],
                s["received"],
                s["product_code"],
                s["brand"],
                s["lot"],
                s["serial"],
                s["summary"],
            ),
        )
    con.commit()
    con.close()


def snapshot(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Full contents of every quality table, for closed-world state diffs."""
    con = sqlite3.connect(path)
    out = {}
    for (name,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ):
        out[name] = sorted(con.execute(f"SELECT * FROM {name}").fetchall(), key=repr)
    con.close()
    return out
