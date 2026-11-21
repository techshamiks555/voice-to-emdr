"""`gate`: check a change, replay a frozen decision, validate the gate, bundle, canary, promote."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from loopkit import hardware
from loopkit.cache import canonical_json
from loopkit.ledger import upsert_rows, utc_now


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "release-gate"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "release_gate").exists():
            return cand
    raise SystemExit("run from the release-gate folder")


def repo_root(start: Path) -> Path:
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=start,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return Path(out) if out else start


def git_commit(root: Path) -> str:
    if shutil.which("git") is None:
        return "unknown"

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=False
        ).stdout.strip()

    out = git("rev-parse", "--short=12", "HEAD")
    dirty = git("status", "--porcelain", "--", "src")
    return (out + ("+dirty" if dirty else "")) if out else "unknown"


def cmd_check(args: argparse.Namespace) -> int:
    from release_gate.gate import MODULES, check, freeze

    repo = repo_root(Path.cwd())
    modules = tuple(args.modules) if args.modules else MODULES
    report = check(repo, args.base, args.head, modules, run_aims=not args.no_aims)
    print(report.markdown())
    if args.out:
        Path(args.out).write_text(json.dumps(report.to_json(), indent=1, sort_keys=True) + "\n")
    if args.freeze:
        freeze(report, Path(args.freeze))
        print(f"frozen to {args.freeze}")
    return 1 if report.blocked else 0


def cmd_replay(args: argparse.Namespace) -> int:
    from release_gate.gate import replay

    report, same = replay(Path(args.case))
    print(report.markdown())
    print(f"replayed verdicts {'match' if same else 'DIFFER FROM'} the recorded decision")
    # A replay reproduces a decision; it succeeds when the verdicts match, blocked or not.
    return 0 if same else 2


def cmd_validate(args: argparse.Namespace) -> int:
    from loopkit.manifest import ItemScores
    from release_gate.scores import load
    from release_gate.validate import run

    root = module_root()
    case = root / "cases" / "validation-baseline"
    search = _case_scores(case, "search") or load(
        repo_root(root),
        "ontology-studio",
        ItemScores(
            file="ledger/raw/search-0.1.0.jsonl",
            key=["qid"],
            score="recall_at_5",
            where={"strategy": "hybrid", "run": 0},
        ),
        None,
    )
    gates = _case_scores(case, "change-gates") or load(
        repo_root(root),
        "ontology-studio",
        ItemScores(
            file="ledger/raw/gates-0.1.0.jsonl",
            key=["case"],
            score="rejected",
            where={"expected": "reject"},
        ),
        None,
    )
    if search is None or gates is None:
        raise SystemExit("baseline item scores not found")
    trials = run(search, gates, trials=args.trials)
    config = {"trials": args.trials, "drop_sizes": [0.01, 0.02, 0.05], "noise_flips": 10}
    meta = {
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False),
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
        "baseline": "ontology-studio search (hybrid recall@5, 624 questions) and change gates",
    }
    raw = Path(args.out) if args.out else root / "ledger" / "raw" / "validation.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for t in trials:
            fh.write(json.dumps(t.__dict__, sort_keys=True) + "\n")
    from release_gate.validate import summary

    for g in summary(trials):
        what = "caught" if g["planted"] else "false blocks"
        size = f" {g['size']:.0%}" if g["kind"] == "drop" else ""
        print(f"{g['kind']}{size}: {what} {g['blocked']} of {g['n']}")
    print(f"raw trials -> {raw}")
    return 0


def _case_scores(case: Path, suite: str):  # type: ignore[no-untyped-def]
    from release_gate.scores import Scores

    path = case / f"{suite}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    return Scores(data["items"], data.get("meta", {}), str(path))


def cmd_canary_demo(args: argparse.Namespace) -> int:
    from release_gate.demo import canary_demo

    root = module_root()
    raw = Path(args.out) if args.out else root / "ledger" / "raw" / "canary.jsonl"
    result = canary_demo(raw, args.started_utc, args.start_commit)
    for name, run in result.items():
        print(f"{name}: {run['outcome']}")
        for e in run["events"]:
            print(f"  {e}")
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    from release_gate.bundle import dumps, make

    repo = repo_root(Path.cwd())
    decision = json.loads(Path(args.decision).read_text()) if args.decision else None
    b = make(repo, args.module, decision)
    data = dumps(b)
    if args.out:
        Path(args.out).write_bytes(data)
    print(f"{args.module} {b['version']} bundle sha256:{b['bundle_sha256']}")
    print(f"{len(b['artifacts'])} artifacts, {len(b['lineage'])} lineage files")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    from release_gate.report import all_rows

    root = module_root()
    rows = all_rows(root)
    if rows:
        upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="gate a candidate (work tree or --head) against --base")
    p.add_argument("--base", required=True, help="git revision of the baseline")
    p.add_argument(
        "--head", default=None, help="git revision of the candidate (default: work tree)"
    )
    p.add_argument("--modules", nargs="+", default=None)
    p.add_argument("--no-aims", action="store_true", help="skip the governance check")
    p.add_argument("--out", default=None, help="write the decision as JSON")
    p.add_argument("--freeze", default=None, help="write a replayable case folder")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("replay", help="re-decide a frozen case offline and compare")
    p.add_argument("case")
    p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("validate", help="planted regressions and clean changes")
    p.add_argument("--trials", type=int, default=200)
    p.add_argument("--out", default=None, help="raw trials file (default: the ledger's)")
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("canary-demo", help="canary with stub endpoints: one rollback, one pass")
    p.add_argument("--out", default=None, help="raw file (default: the ledger's)")
    p.set_defaults(fn=cmd_canary_demo)
    p = sub.add_parser("bundle", help="content-hashed release bundle for a module")
    p.add_argument("module")
    p.add_argument("--decision", default=None, help="gate decision JSON to record")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_bundle)
    p = sub.add_parser("ledger", help="recompute ledger rows from raw results (offline)")
    p.set_defaults(fn=cmd_ledger)
    args = ap.parse_args(argv)
    args.started_utc = utc_now()
    args.start_commit = git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
