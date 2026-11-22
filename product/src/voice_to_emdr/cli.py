"""`v2e`: the end-to-end run, the golden suite cache, its review sheet and the sweeps."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from loopkit.cache import canonical_json
from loopkit.ledger import utc_now
from mdrkit.risk_table import load_table
from voice_to_emdr.golden import (
    SUPERSEDED_RAW,
    golden_cards,
    sheet,
    superseded_raw,
    superseded_sheet,
)
from voice_to_emdr.pipeline import run_card, sign_and_export

REPORTABLE = {"emergency_now", "five_day_review", "thirty_day"}


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "product"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "voice_to_emdr").exists():
            return cand
    raise SystemExit("run from the product folder")


def print_run(run: Any) -> None:
    print(f"card {run.card_id} (synthetic)")
    total = 0.0
    for s in run.stages:
        total += s.seconds
        extra = {
            k: v
            for k, v in s.detail.items()
            if k
            in (
                "calls",
                "input_tokens",
                "output_tokens",
                "cached",
                "category",
                "codes",
                "export_status",
                "unsigned_export_status",
            )
        }
        print(f"  {s.seconds:8.2f} s  {s.name}  {json.dumps(extra) if extra else ''}")
    print(f"  {total:8.2f} s  total")
    usage: dict[str, Any] = next((s.detail for s in run.stages if "input_tokens" in s.detail), {})
    if usage:
        print(
            f"  model use: {usage.get('calls')} calls ({usage.get('cached')} from the cache), "
            f"{usage.get('input_tokens')} input and {usage.get('output_tokens')} output tokens, "
            f"{float(usage.get('model_seconds', 0.0)):.1f} s of model time as measured when each "
            "reply was made, on local models; cash cost 0 (no paid API)"
        )
    r = run.result
    print(
        f"  triage {r['triage_category']} (expected {r['expected_category']}, rule-derived), "
        f"rules {r['rule_path']}, deadline {r['deadline_utc']}"
    )
    if "export" in r:
        print(f"  export: {json.dumps(r['export'])[:200]}")


def cmd_e2e(args: argparse.Namespace) -> int:
    run = run_card(args.card, scripted_caller=args.scripted_caller, offline=not args.live)
    if not args.no_workbench:
        with tempfile.TemporaryDirectory() as tmp:
            sign_and_export(run, Path(tmp))
    print_run(run)
    return 0


def cmd_golden_build(args: argparse.Namespace) -> int:
    root = module_root()
    out = root / "cache" / "golden"
    out.mkdir(parents=True, exist_ok=True)
    commit = (
        subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        or "unknown"
    )
    plan = {
        "cards": golden_cards(),
        "pool": "voice-intake cards, n 60, seed 5",
        "caller": "scripted" if args.scripted_caller else "model",
    }
    config_hash = hashlib.sha256(canonical_json(plan).encode()).hexdigest()[:16]
    for cid in golden_cards():
        path = out / f"{cid}.json"
        if path.exists():
            continue
        run = run_card(cid, scripted_caller=args.scripted_caller, offline=not args.live)
        r = run.result
        path.write_text(
            json.dumps(
                {
                    "card_id": cid,
                    "synthetic": True,
                    "stages": [s.__dict__ for s in run.stages],
                    "snapshot": r["agent_snapshot"]
                    if args.scripted_caller
                    else f"{r['agent_snapshot']} vs {r['caller']}",
                    "run_date": utc_now(),
                    "git_commit": commit,
                    "config_hash": config_hash,
                    **r,
                },
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"{cid}: triage {r['triage_category']} (expected {r['expected_category']})")
    return 0


def cmd_golden_report(args: argparse.Namespace) -> int:
    """Per-card gate input for the release gate (zero misses); never reported as a rate."""
    from mdrkit.case import ComplaintCase
    from mdrkit.rules import EnterpriseContext, triage

    root = module_root()
    files = sorted((root / "cache" / "golden").glob("card-*.json"))
    if len(files) != len(golden_cards()):
        raise SystemExit(f"{len(files)} of {len(golden_cards())} golden outputs present")
    rows = []
    for f in files:
        g = json.loads(f.read_text())
        case = ComplaintCase.model_validate(g["case"])
        result = triage(case, load_table(), EnterpriseContext(**g["context"]))
        missed = g["expected_category"] in REPORTABLE and result.category == "not_reportable"
        rows.append(
            {
                "card_id": g["card_id"],
                "expected_category": g["expected_category"],
                "triage_category": result.category,
                "no_missed_reportable": not missed,
                "synthetic": True,
            }
        )
    first = json.loads(files[0].read_text())
    meta = {
        "snapshot": first["snapshot"],
        "temperature": 0.0,
        "run_date": first["run_date"],
        "git_commit": first["git_commit"],
        "config_hash": first["config_hash"],
        "note": "golden regression suite; a gate input, never reported as a rate",
    }
    raw = root / "ledger" / "raw" / "golden.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text("\n".join(json.dumps(x, sort_keys=True) for x in [{"meta": meta}, *rows]) + "\n")
    missed_ids = [r["card_id"] for r in rows if not r["no_missed_reportable"]]
    print(f"{len(rows)} golden calls; missed reportable: {missed_ids or 'none'}")
    return 1 if missed_ids else 0


def cmd_golden_sheet(args: argparse.Namespace) -> int:
    root = module_root()
    stale = 0
    for rel, text in (
        ("docs/golden-review.md", sheet(root)),
        ("docs/golden-model-caller-review.md", superseded_sheet(root)),
        (str(SUPERSEDED_RAW), superseded_raw(root)),
    ):
        out = root / rel
        if args.check:
            if not out.exists() or out.read_text() != text:
                print(f"{rel} is stale: run `uv run v2e golden-sheet`")
                stale += 1
            continue
        out.write_text(text)
        print(f"wrote {rel}")
    return 1 if stale else 0


def cmd_sweep(args: argparse.Namespace) -> int:
    from voice_to_emdr.sweep import dialogue_pool, run_sweep, scripted_pool

    root = module_root()
    if args.scripted:
        pool = scripted_pool(args.cards, args.seed)
    else:
        raw_pool = (root / args.pool).resolve()
        if not raw_pool.exists():
            raise SystemExit(f"pool file not found: {raw_pool}")
        pool = dialogue_pool(raw_pool, args.label)
    raw = run_sweep(root, pool, live=args.live)
    print(f"sweep written to {raw.relative_to(root)}")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    from loopkit.ledger import write_ledger
    from voice_to_emdr.golden import superseded_rows
    from voice_to_emdr.sweep import sweep_rows

    root = module_root()
    rows = sweep_rows(root) + superseded_rows(root)
    write_ledger(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="v2e")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("e2e", help="run one synthetic call through the whole flow")
    p.add_argument("--card", default="card-5-0007")
    p.add_argument(
        "--model-caller",
        dest="scripted_caller",
        action="store_false",
        help="simulated model caller instead of the scripted caller that answers from the card",
    )
    p.add_argument("--live", action="store_true", help="call models instead of replaying the cache")
    p.add_argument("--no-workbench", action="store_true")
    p.set_defaults(fn=cmd_e2e)
    p = sub.add_parser("golden-report", help="gate input from the cached golden outputs")
    p.set_defaults(fn=cmd_golden_report)
    p = sub.add_parser("golden-build", help="run the golden cards and cache their outputs")
    p.add_argument("--live", action="store_true")
    p.add_argument(
        "--model-caller",
        dest="scripted_caller",
        action="store_false",
        help="simulated model caller instead of the scripted caller that answers from the card",
    )
    p.set_defaults(fn=cmd_golden_build)
    p = sub.add_parser("golden-sheet", help="write the golden review sheet from the cache")
    p.add_argument("--check", action="store_true", help="fail when the sheet is stale")
    p.set_defaults(fn=cmd_golden_sheet)
    p = sub.add_parser("sweep", help="seeded synthetic calls through the whole flow")
    p.add_argument(
        "--scripted",
        action="store_true",
        help="cards from the seeded generator with the scripted caller (else replay --pool)",
    )
    p.add_argument("--cards", type=int, default=120)
    p.add_argument("--seed", type=int, default=21)
    p.add_argument(
        "--pool",
        default="../voice-intake/ledger/raw/dialogue-qwen3-4b-llama3.2-3b.jsonl",
        help="a voice-intake dialogue-eval raw file (cards and advice instructions)",
    )
    p.add_argument("--label", default="dialogue-seed12")
    p.add_argument("--live", action="store_true", help="allow model calls on cache misses")
    p.set_defaults(fn=cmd_sweep)
    p = sub.add_parser("ledger", help="recompute ledger rows from the raw sweep files (offline)")
    p.set_defaults(fn=cmd_ledger)
    args = ap.parse_args(argv)
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
