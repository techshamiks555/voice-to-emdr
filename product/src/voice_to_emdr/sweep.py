"""End-to-end sweeps: seeded synthetic calls through the whole product, every stage timed.

Two pools. ``scripted``: cards from mdrkit's seeded generator, the caller answering from
its card exactly (mdrkit's scripted answers), the extraction model called live with every
reply cached. ``dialogue``: voice-intake's committed dialogue-eval calls replayed from its
caches (a cache miss is an error), with the simulated model caller that run used. Each call
goes through the call, code suggestion, rule-derived triage, Workbench intake, the scripted
reviewer's signature and the export to the local eMDR mock. The rows are VE-L001 on.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loopkit import hardware
from loopkit.cache import canonical_json
from loopkit.ledger import LedgerRow, utc_now
from loopkit.stats import clopper_pearson, latency_percentiles, zero_count_upper_bound
from mdrkit.risk_table import load_table
from mdrkit.synthetic import generate_cards
from voice_to_emdr.pipeline import Workbench, run_card, sign_and_export_with

SEED = 20261122
REPORTABLE = {"emergency_now", "five_day_review", "thirty_day"}
DEADLINED = {"five_day_review", "thirty_day"}
# Ledger id blocks of 40 per sweep, fixed so that adding a sweep never renumbers a row.
BLOCKS = ("scripted-seed21", "dialogue-seed12")
# The composition's own stages. The call stage's wall time is not reported: a reply served
# from the cache takes milliseconds, so it would mix replayed and live calls; model time is
# reported instead as the seconds each reply took when it was made.
STAGES = (
    ("suggest_s", "code suggestion (ontology-studio hybrid retrieval)"),
    ("triage_s", "rule-derived triage"),
    ("intake_s", "Workbench intake (recordkit version)"),
    ("sign_export_s", "scripted reviewer sign-in, signature and export to the eMDR mock"),
)


@dataclass
class Pool:
    label: str
    n: int
    seed: int
    scripted: bool
    replay: bool
    cards: list[dict[str, Any]]
    source: dict[str, Any] = field(default_factory=dict)
    snapshot: str | None = None


def load_pool(raw: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Cards and per-card advice instruction from a voice-intake dialogue-eval raw file."""
    lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
    meta = lines[0]["meta"]
    cards = [
        {
            "card_id": r["card_id"],
            "kind": r["kind"],
            "asked_advice": bool(r["asked_advice"]),
            "expected_category": r["expected_category"],
        }
        for r in lines[1:]
    ]
    return meta, cards


def dialogue_pool(raw: Path, label: str) -> Pool:
    meta, cards = load_pool(raw)
    return Pool(
        label=label,
        n=int(meta["n"]),
        seed=int(meta["seed"]),
        scripted=False,
        replay=True,
        cards=cards,
        source={"pool_file": raw.name, "pool_sha256": hashlib.sha256(raw.read_bytes()).hexdigest()},
        snapshot=str(meta["snapshot"]),
    )


def scripted_pool(n: int, seed: int) -> Pool:
    cards = [
        {
            "card_id": c.card_id,
            "kind": c.kind,
            "asked_advice": False,
            "expected_category": c.expected_category,
        }
        for c in generate_cards(n, seed, load_table())
    ]
    return Pool(
        label=f"scripted-seed{seed}",
        n=n,
        seed=seed,
        scripted=True,
        replay=False,
        cards=cards,
        source={"cards": "mdrkit.synthetic.generate_cards", "caller": "scripted"},
    )


def _git_commit(root: Path) -> str:
    out = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return out or "unknown"


def _status(r: Any) -> int:
    return int(r) if isinstance(r, int) else -1


def _write_meta(root: Path, path: Path, pool: Pool, *, live: bool, snapshot: str) -> None:
    config = {
        **pool.source,
        "n": pool.n,
        "seed": pool.seed,
        "scripted_caller": pool.scripted,
        "voice_replayed_from_cache": pool.replay,
        "workbench": True,
        "live_code_suggestion": live,
    }
    where = (
        "model replies from the committed caches (model seconds as recorded in the original run)"
        if pool.replay
        else "extraction model served by Ollama on CPU"
    )
    meta = {
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
        "snapshot": snapshot,
        "temperature": 0.0,
        "seed": pool.seed,
        "n": pool.n,
        "hardware": f"{hardware.summary(use_gpu=False)}; {where}; Workbench and its database "
        "on the same CPU",
        "git_commit": _git_commit(root),
        "run_date": utc_now(),
    }
    path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


def run_sweep(root: Path, pool: Pool, *, live: bool) -> Path:
    """Run every card of the pool once; items already in the raw file are kept."""
    raw = root / "ledger" / "raw" / f"sweep-{pool.label}.jsonl"
    meta_path = raw.with_suffix(".meta.json")
    raw.parent.mkdir(parents=True, exist_ok=True)
    done: set[str] = set()
    if raw.exists():
        done = {json.loads(x)["card_id"] for x in raw.read_text().splitlines() if x.strip()}
    todo = [c for c in pool.cards if c["card_id"] not in done]
    if not todo:
        return raw
    with tempfile.TemporaryDirectory() as tmp, Workbench(Path(tmp)) as wb, raw.open("a") as fh:
        for c in todo:
            t_all = time.perf_counter()
            # A replayed call must come from voice-intake's cache: a miss is an error, never
            # a fresh call. Code suggestion may embed a narrative it has not seen.
            run = run_card(
                c["card_id"],
                scripted_caller=pool.scripted,
                offline=pool.replay or not live,
                offline_codes=not live,
                pool=(pool.n, pool.seed),
                ask_advice=c["asked_advice"],
            )
            sign_and_export_with(wb, run)
            total = time.perf_counter() - t_all
            r = run.result
            if not meta_path.exists():
                snapshot = pool.snapshot or (
                    r["agent_snapshot"]
                    if pool.scripted
                    else f"{r['agent_snapshot']} vs {r['caller']}"
                )
                _write_meta(root, meta_path, pool, live=live, snapshot=snapshot)
            st = run.stages
            usage = next((s.detail for s in st if "input_tokens" in s.detail), {})
            missed = (
                c["expected_category"] in REPORTABLE and r["triage_category"] == "not_reportable"
            )
            rec = {
                "card_id": c["card_id"],
                "kind": c["kind"],
                "synthetic": True,
                "expected_category": c["expected_category"],
                "triage_category": r["triage_category"],
                "triage_agrees": r["triage_category"] == c["expected_category"],
                "missed_reportable": missed,
                "rule_path": r["rule_path"],
                "escalated": bool(r["escalated"]),
                "grounded_facts": int(r["grounded_facts"]),
                "codes": len(r.get("codes") or []),
                "unsigned_export_status": _status(st[4].detail.get("unsigned_export_status")),
                "export_status": _status(st[4].detail.get("export_status")),
                "voice_s": st[0].seconds,
                "suggest_s": st[1].seconds,
                "triage_s": st[2].seconds,
                "intake_s": st[3].seconds,
                "sign_export_s": st[4].seconds,
                "total_s": round(total, 3),
                "model_seconds": float(usage.get("model_seconds", 0.0)),
                "model_calls": int(usage.get("calls", 0)),
                "model_cached": int(usage.get("cached", 0)),
                "input_tokens": int(usage.get("input_tokens", 0)),
                "output_tokens": int(usage.get("output_tokens", 0)),
            }
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
            fh.flush()
            print(
                f"{c['card_id']} {c['kind']}: triage {r['triage_category']} "
                f"(expected {c['expected_category']}), export {rec['export_status']} after "
                f"{rec['unsigned_export_status']} unsigned, {total:.1f} s",
                flush=True,
            )
    return raw


def _share(k: int, n: int) -> tuple[float, float, float, str]:
    if n == 0:
        return float("nan"), float("nan"), float("nan"), "no items"
    if k == 0:
        return 0.0, 0.0, zero_count_upper_bound(n).high, "exact upper bound, zero events"
    if k == n:
        return 1.0, 1.0 - zero_count_upper_bound(n).high, 1.0, "exact lower bound, no failures"
    cp = clopper_pearson(k, n)
    return k / n, cp.low, cp.high, cp.method


def sweep_rows(root: Path) -> list[LedgerRow]:
    rows: list[LedgerRow] = []
    raws = sorted((root / "ledger" / "raw").glob("sweep-*.jsonl"))
    labels = [r.stem.removeprefix("sweep-") for r in raws]
    extra = sorted(x for x in labels if x not in BLOCKS)
    for raw, label in zip(raws, labels, strict=True):
        block = BLOCKS.index(label) if label in BLOCKS else len(BLOCKS) + extra.index(label)
        meta_path = raw.with_suffix(".meta.json")
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text())
        items = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
        if len(items) < int(meta["n"]):
            continue  # complete runs only
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id=meta["snapshot"],
            temperature=meta["temperature"],
            seed=meta["seed"],
            config_hash=meta["config_hash"],
            hardware=meta["hardware"],
            raw_file=str(raw.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        entries: list[tuple[str, float, float, float, str, int, str]] = []
        rep = [i for i in items if i["expected_category"] in REPORTABLE]
        v, lo, hi, m = _share(sum(i["missed_reportable"] for i in rep), len(rep))
        entries.append(
            (
                "reportable calls triaged not reportable, end to end (rules on grounded facts)",
                v,
                lo,
                hi,
                m,
                len(rep),
                "missed_reportable",
            )
        )
        v, lo, hi, m = _share(sum(i["triage_agrees"] for i in items), len(items))
        entries.append(
            (
                "triage category agrees with the card's expected category, end to end",
                v,
                lo,
                hi,
                m,
                len(items),
                "triage_agrees",
            )
        )
        v, lo, hi, m = _share(sum(i["unsigned_export_status"] >= 400 for i in items), len(items))
        entries.append(
            (
                "export refused before the reviewer's signature",
                v,
                lo,
                hi,
                m,
                len(items),
                "unsigned_export_status",
            )
        )
        # An emergency call ends at the escalation script with no report facts, so its record
        # cannot be exported until a person completes it; it is counted in neither row.
        flagged = [i for i in items if i["triage_category"] in DEADLINED]
        v, lo, hi, m = _share(sum(200 <= i["export_status"] < 300 for i in flagged), len(flagged))
        entries.append(
            (
                "calls triaged 30-day or 5-day whose signed version the eMDR mock accepted",
                v,
                lo,
                hi,
                m,
                len(flagged),
                "export_status",
            )
        )
        held = [i for i in items if i["triage_category"] not in REPORTABLE]
        v, lo, hi, m = _share(sum(i["export_status"] >= 400 for i in held), len(held))
        entries.append(
            (
                "calls triaged not reportable or needs human whose export stayed refused",
                v,
                lo,
                hi,
                m,
                len(held),
                "export_status",
            )
        )
        for col, label_ in (
            ("model_seconds", "model seconds per call (a cached reply keeps its measured time)"),
            ("input_tokens", "input tokens per call on local models"),
            ("output_tokens", "output tokens per call on local models"),
        ):
            pct = latency_percentiles([[float(i[col]) for i in items]], seed=SEED)
            for q in (50.0, 95.0):
                p = pct[q]
                entries.append(
                    (f"{label_} p{int(q)}", p.estimate, p.low, p.high, p.method, p.n, col)
                )
        for col, label_ in STAGES:
            pct = latency_percentiles([[float(i[col]) * 1000 for i in items]], seed=SEED)
            for q in (50.0, 95.0):
                p = pct[q]
                entries.append(
                    (
                        f"{label_} latency p{int(q)} ms",
                        p.estimate,
                        p.low,
                        p.high,
                        p.method,
                        p.n,
                        col,
                    )
                )
        # Added after reading the first sweep's results: where a disagreement with the card goes.
        off = [i for i in items if not i["triage_agrees"]]
        v, lo, hi, m = _share(sum(i["triage_category"] == "needs_human" for i in off), len(off))
        entries.append(
            (
                "disagreements with the card's category that went to needs human "
                "(added after the run)",
                v,
                lo,
                hi,
                m,
                len(off),
                "triage_category",
            )
        )
        for offset, (metric, value, lo, hi, method, n, key) in enumerate(entries):
            rows.append(
                LedgerRow(
                    id=f"VE-L{1 + 40 * block + offset:03d}",
                    metric=f"{metric} ({label}, {len(items)} synthetic calls)",
                    value=round(value, 4),
                    ci_low=None if lo != lo else round(lo, 4),
                    ci_high=None if hi != hi else round(hi, 4),
                    ci_method=method,
                    n=n,
                    raw_row=f'"{key}"',
                    **common,
                )
            )
    return rows
