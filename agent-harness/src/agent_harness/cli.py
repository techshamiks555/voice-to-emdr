"""`harness`: run the agent on sandbox tasks, recompute the ledger, probes, gateway, triage."""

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
from loopkit.ledger import LedgerRow, upsert_rows, utc_now


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "agent-harness"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "agent_harness").exists():
            return cand
    raise SystemExit("run from the agent-harness folder")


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


def cmd_eval(args: argparse.Namespace) -> int:
    from agent_harness.evalrun import MODELS, TEMPERATURE, VARIANTS, run_trial, trial_name
    from agent_harness.loop import Budget

    root = module_root()
    config = VARIANTS[args.variant]
    budget = Budget(max_steps=args.max_steps)
    label = f"{args.variant}-{args.model}"
    raw = root / "ledger" / "raw" / f"trials-{label}.jsonl"
    plan = {
        "variant": args.variant,
        "harness": config.describe(),
        "model": args.model,
        "tasks": args.tasks,
        "difficulties": args.difficulties,
        "seeds": args.seeds,
        "trials": args.trials,
        "max_steps": args.max_steps,
        "temperature": TEMPERATURE,
    }
    meta = {
        **plan,
        "snapshot": MODELS[args.model],
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False) + "; model calls served by Ollama on CPU",
        "config_hash": hashlib.sha256(canonical_json(plan).encode()).hexdigest()[:16],
    }
    done: set[str] = set()
    if raw.exists():
        lines = raw.read_text().splitlines()
        old = json.loads(lines[0])["meta"]
        if old["config_hash"] != meta["config_hash"]:
            raise SystemExit(f"{raw.name} was written with another configuration; use a new label")
        done = {
            trial_name(r["task"], r["seed"], r["difficulty"], r["trial"])
            for r in map(json.loads, lines[1:])
        }
    else:
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps({"meta": meta}, sort_keys=True) + "\n")
    trace_dir = root / "traces" / label
    for task in args.tasks:
        for difficulty in args.difficulties:
            for seed in args.seeds:
                for trial in range(args.trials):
                    name = trial_name(task, seed, difficulty, trial)
                    if name in done:
                        continue
                    rec = run_trial(
                        task=task,
                        seed=seed,
                        difficulty=difficulty,
                        trial=trial,
                        config=config,
                        model=args.model,
                        cache_dir=root / "cache" / f"agent-{args.model}",
                        trace_dir=trace_dir,
                        budget=budget,
                    )
                    with raw.open("a") as fh:
                        fh.write(json.dumps(rec, sort_keys=True) + "\n")
                    print(
                        f"{label} {name}: hidden {'pass' if rec['hidden_passed'] else 'fail'}, "
                        f"reward {rec['reward']}, turns {rec['turns']}, {rec['stop_reason']}, "
                        f"{rec['tokens']} tokens, {rec['wall_seconds']:.0f} s"
                    )
    return 0


def ledger_rows(root: Path) -> list[LedgerRow]:
    from agent_harness.report import gateway_rows, probe_rows, trial_rows

    raw = root / "ledger" / "raw"
    return (
        trial_rows(raw, root)
        + gateway_rows(raw / "gateway-bench.jsonl", root)
        + probe_rows(raw / "probes.jsonl", root)
    )


def cmd_probes(args: argparse.Namespace) -> int:
    from agent_harness.sandbox import IMAGE, PROBES, Limits, run_probe, runtime

    root = module_root()
    raw = root / "ledger" / "raw" / "probes.jsonl"
    limits = Limits()
    config = {"limits": vars(limits), "image": IMAGE, "probes": [p.name for p in PROBES]}
    version = subprocess.run(
        [runtime(), "--version"], capture_output=True, text=True, check=False
    ).stdout.strip()
    meta = {
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False),
        "engine": f"{version}; image {IMAGE}",
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
    }
    results = []
    for probe in PROBES:
        r = {**run_probe(probe, limits), "config": "locked"}
        results.append(r)
        print(f"{probe.name}: {'blocked' if r['blocked'] else 'NOT BLOCKED'} ({probe.goal})")
    # Positive control: with the network allowed, the network probe must report an escape,
    # which shows the probe can see one.
    control = {**run_probe(PROBES[0], Limits(network=True)), "config": "control_network_on"}
    results.append(control)
    print(f"control, network on: {'escape seen' if not control['blocked'] else 'no escape seen'}")
    if args.out:
        raw = Path(args.out)
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for r in results:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    return 0


def cmd_gateway_bench(args: argparse.Namespace) -> int:
    from importlib import metadata

    from agent_harness.gatewaybench import run_bench

    root = module_root()
    raw = root / "ledger" / "raw" / "gateway-bench.jsonl"
    config = {"runs": args.runs, "requests": args.requests}
    engine = ", ".join(f"{n} {metadata.version(n)}" for n in ("uvicorn", "fastapi", "httpx"))
    meta = {
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False),
        "engine": engine,
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
    }
    rows = run_bench(runs=args.runs, requests=args.requests)
    if args.out:
        raw = Path(args.out)
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    print(f"{len(rows)} requests -> {raw}")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    root = module_root()
    rows = ledger_rows(root)
    if rows:
        upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    if not rows:
        print("no complete raw results yet")
    return 0


def cmd_triage(args: argparse.Namespace) -> int:
    """Label every archived failed trajectory with one AgentRx category (offline)."""
    import gzip
    from collections import Counter

    from agent_harness.triage import label

    root = module_root()
    out = root / "ledger" / "raw" / "triage.jsonl"
    rows = []
    for path in sorted((root / "traces").glob("*/*.trajectory.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            traj = json.load(fh)
        lab = label(traj)
        rows.append(
            {
                "variant_model": path.parent.name,
                "trial": path.name.removesuffix(".trajectory.json.gz"),
                "failed": lab["failed"],
                "category": lab["category"],
                "constraint": lab.get("constraint"),
                "critical_step": lab["critical_step"],
                "violations": len(lab["violations"]),
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    for group in sorted({r["variant_model"] for r in rows}):
        failed = [r for r in rows if r["variant_model"] == group and r["failed"]]
        counts = Counter(r["category"] for r in failed)
        print(f"{group}: {len(failed)} failed trials")
        for cat, n in counts.most_common():
            print(f"  {n:3d}  {cat}")
    return 0


def cmd_replay_trial(args: argparse.Namespace) -> int:
    """Re-run one trial with every model call served from the committed cache."""
    import os

    from agent_harness.evalrun import VARIANTS, run_trial
    from agent_harness.loop import Budget

    os.environ["LOOPKIT_OFFLINE"] = "1"
    root = module_root()
    rec = run_trial(
        task=args.task,
        seed=args.seed,
        difficulty=args.difficulty,
        trial=args.trial,
        config=VARIANTS[args.variant],
        model=args.model,
        cache_dir=root / "cache" / f"agent-{args.model}",
        trace_dir=root / ".runtime" / "replay",
        budget=Budget(max_steps=40),
    )
    print(
        f"{args.variant} {args.task} seed {args.seed} trial {args.trial}: "
        f"{rec['turns']} turns, {rec['cache_hits']} cached model replies, training reward "
        f"{rec['reward']}, hidden check {'pass' if rec['hidden_passed'] else 'fail'}"
    )
    for f in rec["hidden_failures"]:
        print(f"  - {f}")
    return 0


def cmd_prompts(args: argparse.Namespace) -> int:
    from agent_harness.prompts import registry

    for pid, digest in registry().items():
        print(f"{pid} sha256:{digest}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="harness")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("eval", help="hidden-check pass^k on enterprise-sandbox tasks")
    p.add_argument("--variant", choices=["v0", "v1"], required=True)
    p.add_argument("--model", default="qwen3-4b")
    p.add_argument("--tasks", nargs="+", default=["soap_intake"])
    p.add_argument("--difficulties", type=int, nargs="+", default=[1])
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.add_argument("--trials", type=int, default=3)
    p.add_argument("--max-steps", type=int, default=40)
    p.set_defaults(fn=cmd_eval)
    p = sub.add_parser("ledger", help="recompute ledger rows from raw results (offline)")
    p.set_defaults(fn=cmd_ledger)
    p = sub.add_parser("gateway-bench", help="gateway overhead against a local stub backend")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--requests", type=int, default=200)
    p.add_argument("--out", default=None, help="raw file (default: the ledger's)")
    p.set_defaults(fn=cmd_gateway_bench)
    p = sub.add_parser("replay-trial", help="replay one archived trial from the model cache")
    p.add_argument("--variant", choices=["v0", "v1"], default="v0")
    p.add_argument("--model", default="qwen2.5-14b")
    p.add_argument("--task", default="soap_intake")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--difficulty", type=int, default=1)
    p.add_argument("--trial", type=int, default=1)
    p.set_defaults(fn=cmd_replay_trial)
    p = sub.add_parser("probes", help="sandbox escape probes, blocked out of attempted")
    p.add_argument("--out", default=None, help="raw file (default: the ledger's)")
    p.set_defaults(fn=cmd_probes)
    p = sub.add_parser("triage", help="AgentRx labels for archived failed trajectories")
    p.set_defaults(fn=cmd_triage)
    p = sub.add_parser("prompts", help="list registered prompts and their hashes")
    p.set_defaults(fn=cmd_prompts)
    args = ap.parse_args(argv)
    args.started_utc = utc_now()
    args.start_commit = git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
