"""loopkit command line: ledgers, claims-check, cache compaction, snapshots, hardware, spend."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from loopkit import hardware
from loopkit.cache import ResponseCache
from loopkit.claims import check_repository
from loopkit.client import resolve_ollama_snapshot
from loopkit.ledger import LEDGER_PATH, PREFIX_BY_MODULE, check_raw_files, read_ledger
from loopkit.manifest import load_manifest


def _modules(root: Path, only: str | None) -> list[Path]:
    names = [only] if only else list(PREFIX_BY_MODULE)
    return [root / n for n in names if (root / n / "evals.yaml").exists()]


def validate_ledgers(root: Path, only: str | None = None) -> list[str]:
    problems: list[str] = []
    seen: dict[str, str] = {}
    for mod in _modules(root, only):
        prefix = PREFIX_BY_MODULE[mod.name]
        try:
            rows = read_ledger(mod / LEDGER_PATH)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        for r in rows:
            if not r.id.startswith(prefix + "-") and not r.id.startswith("GV-"):
                problems.append(f"{mod.name}: row {r.id} does not use prefix {prefix}")
            if r.id in seen:
                problems.append(f"{r.id} appears in {seen[r.id]} and {mod.name}")
            seen[r.id] = mod.name
        problems += [f"{mod.name}: {p}" for p in check_raw_files(mod, rows)]
    return problems


def cmd_ledgers(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    env = {**os.environ, "LOOPKIT_OFFLINE": "1"}
    status = 0
    for mod in _modules(root, args.module):
        manifest = load_manifest(mod / "evals.yaml")
        before = (mod / LEDGER_PATH).read_bytes() if (mod / LEDGER_PATH).exists() else b""
        for command in manifest.ledger_commands:
            print(f"[{mod.name}] {command}")
            if subprocess.run(command, shell=True, cwd=mod, env=env).returncode != 0:
                print(f"[{mod.name}] FAILED: {command}", file=sys.stderr)
                status = 1
        after = (mod / LEDGER_PATH).read_bytes() if (mod / LEDGER_PATH).exists() else b""
        if args.check and before != after:
            print(f"[{mod.name}] ledger changed on regeneration", file=sys.stderr)
            status = 1
        if not manifest.ledger_commands:
            print(f"[{mod.name}] no ledger commands yet")
    problems = validate_ledgers(root, args.module)
    for p in problems:
        print(p, file=sys.stderr)
    return 1 if problems else status


def cmd_validate(args: argparse.Namespace) -> int:
    problems = validate_ledgers(Path(args.root).resolve(), args.module)
    for p in problems:
        print(p, file=sys.stderr)
    print(f"ledger validation: {len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_claims(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    extra = [Path(p).resolve() for p in args.extra if Path(p).exists()]
    problems = check_repository(root, extra)
    for p in problems:
        print(p.render())
    print(f"claims-check: {len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_compact(args: argparse.Namespace) -> int:
    cache = ResponseCache(Path(args.directory))
    path = cache.compact(args.name)
    print(f"{len(cache)} entries -> {path}")
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    for tag in args.tags:
        print(resolve_ollama_snapshot(tag))
    return 0


def cmd_hardware(args: argparse.Namespace) -> int:
    info = hardware.capture()
    print(json.dumps(info, indent=2))
    print(hardware.summary(info))
    return 0


def cmd_spend(args: argparse.Namespace) -> int:
    totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"calls": 0, "cached": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}
    )
    for path in args.usage:
        p = Path(path)
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            rec = json.loads(line)
            t = totals[rec["snapshot"]]
            t["calls"] += 1
            t["cached"] += int(rec["cached"])
            if not rec["cached"]:
                t["input_tokens"] += rec["input_tokens"]
                t["output_tokens"] += rec["output_tokens"]
                t["seconds"] += rec["seconds"]
    out = {
        "cash_usd": 0.0,
        "note": "local models only; cost is tokens and seconds",
        "by_snapshot": totals,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="loopkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ledgers", help="regenerate ledgers offline from cached outputs")
    p.add_argument("--root", default=".")
    p.add_argument("--module")
    p.add_argument("--check", action="store_true", help="fail if regeneration changes a ledger")
    p.set_defaults(fn=cmd_ledgers)
    p = sub.add_parser("validate", help="validate ledger rows and raw files")
    p.add_argument("--root", default=".")
    p.add_argument("--module")
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("claims-check", help="every published number cites a ledger row")
    p.add_argument("--root", default=".")
    p.add_argument("--extra", nargs="*", default=[])
    p.set_defaults(fn=cmd_claims)
    p = sub.add_parser("cache-compact", help="fold cache shards into one gzip file")
    p.add_argument("directory")
    p.add_argument("--name", default="cache")
    p.set_defaults(fn=cmd_compact)
    p = sub.add_parser("snapshot", help="pin local Ollama tags to snapshot ids")
    p.add_argument("tags", nargs="+")
    p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser("hardware", help="print the hardware string for ledger rows")
    p.set_defaults(fn=cmd_hardware)
    p = sub.add_parser("spend", help="aggregate usage logs into a spend file")
    p.add_argument("--usage", nargs="+", default=[".runtime/usage.jsonl"])
    p.add_argument("--out", default=".private/spend.json")
    p.set_defaults(fn=cmd_spend)
    args = ap.parse_args(argv)
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
