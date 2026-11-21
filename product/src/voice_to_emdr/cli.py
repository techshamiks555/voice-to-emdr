"""`v2e`: the end-to-end run, the golden suite cache and its review sheet."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from mdrkit.risk_table import load_table
from mdrkit.synthetic import generate_cards
from voice_to_emdr.pipeline import run_card, sign_and_export

# The golden suite: 20 cards from the voice-intake card pool (60 cards, seed 5), chosen by
# kind from a benign complaint to a death, with 5-day cases, non-reportable negatives,
# user error and ambiguous reports. The ids are fixed so the cached outputs stay valid.
GOLDEN_KINDS = {
    "benign_not_likely": 2,
    "malfunction_likely": 2,
    "serious_injury": 3,
    "death": 2,
    "five_day": 2,
    "emergency": 2,
    "user_error": 3,
    "ambiguous": 2,
    "unknown_risk": 2,
}
REPORTABLE = {"emergency_now", "five_day_review", "thirty_day"}


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "product"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "voice_to_emdr").exists():
            return cand
    raise SystemExit("run from the product folder")


def golden_cards() -> list[str]:
    out: list[str] = []
    cards = generate_cards(60, 5, load_table())
    for kind, n in GOLDEN_KINDS.items():
        out += [c.card_id for c in cards if c.kind == kind][:n]
    return out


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
            f"  model use: {usage.get('calls')} calls, {usage.get('input_tokens')} input and "
            f"{usage.get('output_tokens')} output tokens on local models; cash cost 0 (no paid API)"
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
    for cid in golden_cards():
        path = out / f"{cid}.json"
        if path.exists():
            continue
        run = run_card(cid, scripted_caller=False, offline=not args.live)
        r = run.result
        path.write_text(
            json.dumps(
                {
                    "card_id": cid,
                    "synthetic": True,
                    "stages": [s.__dict__ for s in run.stages],
                    **r,
                },
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"{cid}: triage {r['triage_category']} (expected {r['expected_category']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="v2e")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("e2e", help="run one synthetic call through the whole flow")
    p.add_argument("--card", default="card-5-0007")
    p.add_argument("--scripted-caller", action="store_true")
    p.add_argument("--live", action="store_true", help="call models instead of replaying the cache")
    p.add_argument("--no-workbench", action="store_true")
    p.set_defaults(fn=cmd_e2e)
    p = sub.add_parser("golden-build", help="run the golden cards and cache their outputs")
    p.add_argument("--live", action="store_true")
    p.set_defaults(fn=cmd_golden_build)
    args = ap.parse_args(argv)
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
