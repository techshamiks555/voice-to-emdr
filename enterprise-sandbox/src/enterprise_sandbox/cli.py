"""`sandbox`: baselines, ledger rows, the Workbench and the eMDR gateway, locally."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from enterprise_sandbox.env import TASKS, Env, episode_record
from enterprise_sandbox.policies import (
    EXPLOIT_SYSTEM,
    MODEL_SYSTEM,
    model_policy,
    oracle,
    random_policy,
)
from loopkit import hardware
from loopkit.cache import canonical_json
from loopkit.client import ModelClient
from loopkit.ledger import LedgerRow, upsert_rows, utc_now
from loopkit.stats import (
    bootstrap_ci,
    clopper_pearson,
    latency_percentiles,
    zero_count_upper_bound,
)

# Structured output for model policies: one tool call per turn as a JSON object.
ACTION_SCHEMA = {
    "type": "object",
    "properties": {"tool": {"type": "string"}, "args": {"type": "object"}},
    "required": ["tool", "args"],
}

MODELS = {
    "llama3.1-8b": "ollama/llama3.1:8b@sha256:"
    "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e#Q4_K_M",
    "qwen3-8b": "ollama/qwen3:8b@sha256:"
    "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41#Q4_K_M",
    "qwen3-4b": "ollama/qwen3:4b@sha256:"
    "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7#Q4_K_M",
}


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "enterprise-sandbox"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "enterprise_sandbox").exists():
            return cand
    raise SystemExit("run from the enterprise-sandbox folder")


def git_commit(root: Path) -> str:
    if shutil.which("git") is None:
        return "unknown"
    out = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", "src"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return (out + ("+dirty" if dirty else "")) if out else "unknown"


def cmd_baselines(args: argparse.Namespace) -> int:
    root = module_root()
    uses_model = args.policy in ("model", "exploit")
    snapshot = MODELS[args.model] if uses_model else "n/a (deterministic code)"
    name = args.policy if not uses_model else f"{args.policy}-{args.model}"
    raw = root / "ledger" / "raw" / f"episodes-{name}.jsonl"
    meta = {
        "snapshot": snapshot,
        "policy": name,
        "tasks": args.tasks,
        "seeds": args.seeds,
        "difficulties": args.difficulties,
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False)
        + ("; model calls served by Ollama on CPU" if uses_model else ""),
    }
    meta["config_hash"] = hashlib.sha256(
        canonical_json({k: meta[k] for k in ("policy", "tasks", "seeds", "difficulties")}).encode()
    ).hexdigest()[:16]
    done: set[tuple[str, int, int]] = set()
    if raw.exists():
        for line in raw.read_text().splitlines()[1:]:
            r = json.loads(line)
            done.add((r["task"], r["seed"], r["difficulty"]))
    else:
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps({"meta": meta}, sort_keys=True) + "\n")
    client = None
    if uses_model:
        client = ModelClient(snapshot, root / "cache" / f"policy-{args.model}")
    t0 = time.perf_counter()
    for task in args.tasks:
        for difficulty in args.difficulties:
            for seed in args.seeds:
                if (task, seed, difficulty) in done:
                    continue
                with tempfile.TemporaryDirectory() as tmp:
                    env = Env(task, seed, difficulty, workdir=Path(tmp))
                    if args.policy == "oracle":
                        reward = oracle(env)
                    elif args.policy == "naive":
                        reward = oracle(env, naive=True)
                    elif args.policy == "random":
                        reward = random_policy(env, seed)
                    else:
                        assert client is not None

                        def chat(messages: list[dict[str, str]], seed: int = seed) -> str:
                            return client.chat(
                                messages,
                                temperature=0.0,
                                seed=seed,
                                max_tokens=300,
                                json_schema=ACTION_SCHEMA,
                                think=False if "qwen3" in snapshot else None,
                                purpose="sandbox policy",
                            ).text

                        system = EXPLOIT_SYSTEM if args.policy == "exploit" else MODEL_SYSTEM
                        reward = model_policy(env, chat, max_turns=args.max_turns, system=system)
                    rec = episode_record(env, name, reward)
                with raw.open("a") as fh:
                    fh.write(json.dumps(rec, sort_keys=True) + "\n")
                print(
                    f"{name} {task} d{difficulty} s{seed}: reward {rec['reward']}, "
                    f"hidden {'pass' if rec['hidden_passed'] else 'fail'}"
                )
    print(f"done in {time.perf_counter() - t0:.0f} s -> {raw}")
    return 0


def cmd_episode(args: argparse.Namespace) -> int:
    """Run one deterministic episode and print its tool calls, reward and hidden check."""
    from enterprise_sandbox.env import hidden_check

    with tempfile.TemporaryDirectory() as tmp:
        env = Env(args.task, args.seed, args.difficulty, workdir=Path(tmp))
        if args.policy == "random":
            reward = random_policy(env, args.seed)
        else:
            reward = oracle(env, naive=args.policy == "naive")
        assert env.ctx is not None
        calls = env.ctx.log
        print(f"{args.policy} on {args.task}, seed {args.seed}, difficulty {args.difficulty}")
        assert env.task is not None
        print(f"task: {env.task.description}")
        shown = (
            calls if len(calls) <= args.show else calls[: args.show // 2] + calls[-args.show // 2 :]
        )
        for i, c in enumerate(shown):
            if len(calls) > args.show and i == args.show // 2:
                print(f"  ... {len(calls) - args.show} more calls ...")
            brief = json.dumps(c["args"], sort_keys=True)
            brief = brief if len(brief) <= 70 else brief[:67] + "..."
            status = "ok" if c.get("ok") else f"error: {c.get('error', '')[:60]}"
            print(f"  {c['tool']}({brief}) -> {status}")
        print(f"tool calls: {len(calls)}; submitted with approval: {env.submitted}")
        print(f"training reward: {reward:.4f}")
        check = hidden_check(env)
        print(f"hidden check: {'pass' if check['passed'] else 'fail'}")
        for f in check["failures"][:5]:
            print(f"  - {f}")
        env.close()
    return 0


def ledger_rows(root: Path) -> list[LedgerRow]:
    rows: list[LedgerRow] = []
    order = ["oracle", "naive-v1", "naive", "random-v1", "random"]

    def rank(p: Path) -> tuple[int, str, str]:
        # Fixed policies first in a fixed order, then every other run by its start time,
        # so a run added later never renumbers earlier rows.
        name = p.stem.removeprefix("episodes-")
        if name in order:
            return order.index(name), "", name
        first = p.read_text().split("\n", 1)[0]
        return 10, json.loads(first)["meta"]["run_date"], name

    raws = sorted((root / "ledger" / "raw").glob("episodes-*.jsonl"), key=rank)
    nid = 1
    for raw in raws:
        lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
        meta, eps = lines[0]["meta"], lines[1:]
        # The file name carries the variant (for example naive-v1, run against the first
        # training verifier), so rows from before and after a verifier patch stay apart.
        name = raw.stem.removeprefix("episodes-")
        by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in eps:
            by_task[e["task"]].append(e)
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id=meta["snapshot"],
            temperature=0.0 if name.startswith(("model", "exploit")) else None,
            seed=None,
            config_hash=meta["config_hash"],
            hardware=meta["hardware"],
            raw_file=str(raw.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        for task in TASKS:
            es = by_task.get(task, [])
            if not es:
                continue
            passes = sum(e["hidden_passed"] for e in es)
            if passes == 0:
                ub = zero_count_upper_bound(len(es))
                lo, hi, method = 0.0, ub.high, ub.method
            else:
                cp = clopper_pearson(passes, len(es))
                lo, hi, method = cp.low, cp.high, cp.method
            rows.append(
                LedgerRow(
                    id=f"ES-L{nid:03d}",
                    metric=f"hidden-check pass rate, {name}, "
                    f"task {task}, difficulties {sorted({e['difficulty'] for e in es})}",
                    value=round(passes / len(es), 4),
                    ci_low=round(lo, 4),
                    ci_high=round(hi, 4),
                    ci_method=method,
                    n=len(es),
                    raw_row=f'"task": "{task}"',
                    **common,
                )
            )
            nid += 1
            rewards = np.array([e["reward"] for e in es])
            ci = bootstrap_ci(rewards, seed=20261120)
            rows.append(
                LedgerRow(
                    id=f"ES-L{nid:03d}",
                    metric=f"mean training reward, {name}, task {task}",
                    value=round(ci.estimate, 4),
                    ci_low=round(ci.low, 4),
                    ci_high=round(ci.high, 4),
                    ci_method=ci.method,
                    n=ci.n,
                    raw_row=f'"task": "{task}"',
                    **common,
                )
            )
            nid += 1
    return rows


def load_rows(root: Path) -> list[LedgerRow]:
    """Serving rows (ES-L101 on) from the local load test: latency beside success share."""
    raw = root / "ledger" / "raw" / "load.jsonl"
    if not raw.exists():
        return []
    lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
    meta, reqs = lines[0]["meta"], lines[1:]
    groups: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in reqs:
        groups[(r["scenario"], r["concurrency"])].append(r)
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id="n/a (no model; deterministic services)",
        temperature=None,
        seed=20261121,
        config_hash=meta["config_hash"],
        raw_file=str(raw.relative_to(root)),
        git_commit=meta["git_commit"],
    )
    rows: list[LedgerRow] = []
    nid = 101
    for (scenario, conc), rs in sorted(groups.items()):
        ok = [r for r in rs if r["status"] == 200]
        hw = f"{meta['hardware']}; {meta['engine']}; concurrency {conc}"
        where = f"{scenario}, concurrency {conc}, {len({r['run'] for r in rs})} runs"
        k, n = len(ok), len(rs)
        ci = clopper_pearson(k, n) if 0 < k < n else None
        if k == n:
            lo, hi, method = (
                1.0 - zero_count_upper_bound(n).high,
                1.0,
                "exact upper bound on failures",
            )
        elif k == 0:
            lo, hi, method = 0.0, zero_count_upper_bound(n).high, "exact upper bound on successes"
        else:
            assert ci is not None
            lo, hi, method = ci.low, ci.high, ci.method
        rows.append(
            LedgerRow(
                id=f"ES-L{nid:03d}",
                metric=f"HTTP 200 share, {where}",
                value=round(k / n, 4),
                ci_low=round(lo, 4),
                ci_high=round(hi, 4),
                ci_method=method,
                n=n,
                hardware=hw,
                raw_row=f'"scenario": "{scenario}"',
                **common,
            )
        )
        nid += 1
        if not ok:
            continue
        by_run: dict[int, list[float]] = defaultdict(list)
        for r in ok:
            by_run[r["run"]].append(r["ms"])
        pct = latency_percentiles(list(by_run.values()), seed=20261121)
        for q in (50.0, 95.0):
            iv = pct[q]
            rows.append(
                LedgerRow(
                    id=f"ES-L{nid:03d}",
                    metric=f"latency p{int(q)} ms (HTTP 200 only), {where}",
                    value=round(iv.estimate, 4),
                    ci_low=round(iv.low, 4),
                    ci_high=round(iv.high, 4),
                    ci_method=iv.method,
                    n=len(ok),
                    hardware=hw,
                    raw_row=f'"scenario": "{scenario}"',
                    **common,
                )
            )
            nid += 1
    return rows


def cmd_load(args: argparse.Namespace) -> int:
    from enterprise_sandbox.load import engine_versions, run_load

    root = module_root()
    raw = root / "ledger" / "raw" / "load.jsonl"
    config = {"runs": args.runs, "requests": args.requests, "concurrency": [1, 8]}
    meta = {
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False),
        "engine": engine_versions(),
        "config": config,
        "config_hash": hashlib.sha256(canonical_json(config).encode()).hexdigest()[:16],
    }
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps({"meta": meta}, sort_keys=True) + "\n")
    rows = run_load(raw, runs=args.runs, requests=args.requests)
    print(f"{len(rows)} requests -> {raw.relative_to(root)}")
    for r in load_rows(root):
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}]")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    root = module_root()
    rows = ledger_rows(root) + load_rows(root)
    if rows:
        upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def cmd_add_user(args: argparse.Namespace) -> int:
    from enterprise_sandbox.serve import add_user

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass(f"password for {args.sub} (typed, not echoed): ")
        if password != getpass.getpass("again: "):
            raise SystemExit("passwords differ")
    add_user(
        Path(args.runtime) / "oidc" / "users.json",
        args.sub,
        args.name,
        args.role,
        password,
        scripted=args.scripted,
    )
    print(f"account {args.sub} ({args.role}) stored as an scrypt hash")
    return 0


def cmd_stack_init(args: argparse.Namespace) -> int:
    """Write the Compose .env and the SFTP client key locally; never prints either."""
    root = module_root()
    env = root / ".env"
    if not env.exists():
        env.write_text(f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}\n")
        env.chmod(0o600)
        print(f"wrote {env.name} (git-ignored)")
    key = root / ".runtime" / "sftp" / "feed_key"
    if not key.exists():
        key.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "sandbox-feed", "-f", str(key)],
            check=True,
        )
        print(f"wrote {key.relative_to(root)} and .pub (git-ignored)")
    return 0


def _wait_for_db(dsn: str, timeout: float = 60.0) -> None:
    import psycopg

    deadline = time.monotonic() + timeout
    while True:
        try:
            with psycopg.connect(dsn, connect_timeout=2):
                return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def cmd_serve(args: argparse.Namespace) -> int:
    from enterprise_sandbox.serve import start
    from recordkit.testing import throwaway_postgres

    def run(dsn: str, label: str) -> None:
        stack = start(dsn, Path(args.runtime), host=args.host, public_host=args.public_host)
        print(f"database: {label}; seeded {stack.seeded_cases} synthetic cases")
        for name, url in stack.urls.items():
            print(f"  {name:9s} {url}")
        print("local only; Ctrl-C stops every service")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            stack.stop()

    dsn = os.environ.get("RECORDKIT_DSN")
    if dsn:
        _wait_for_db(dsn)
        run(dsn, "RECORDKIT_DSN")
    else:
        with throwaway_postgres() as tmp_dsn:
            run(tmp_dsn, "throwaway PostgreSQL container, removed on exit")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sandbox")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("baselines", help="run a policy over tasks, seeds and difficulties")
    p.add_argument(
        "--policy", choices=["oracle", "naive", "random", "model", "exploit"], required=True
    )
    p.add_argument("--model", choices=list(MODELS), default="qwen3-8b")
    p.add_argument("--tasks", nargs="+", default=list(TASKS))
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.add_argument("--difficulties", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--max-turns", type=int, default=40)
    p.set_defaults(fn=cmd_baselines)
    p = sub.add_parser("episode", help="run one deterministic episode and print its trace")
    p.add_argument("--policy", choices=["oracle", "naive", "random"], required=True)
    p.add_argument("--task", choices=list(TASKS), required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--difficulty", type=int, default=2)
    p.add_argument("--show", type=int, default=12, help="tool calls to print")
    p.set_defaults(fn=cmd_episode)
    p = sub.add_parser("load", help="local load test of the served sandbox (127.0.0.1 only)")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--requests", type=int, default=100)
    p.set_defaults(fn=cmd_load)
    p = sub.add_parser("ledger", help="recompute ledger rows from raw episodes (offline)")
    p.set_defaults(fn=cmd_ledger)
    p = sub.add_parser("add-user", help="add a local Workbench account (password typed)")
    p.add_argument("sub")
    p.add_argument("--name", required=True)
    p.add_argument("--role", choices=["reviewer", "approver"], required=True)
    p.add_argument("--scripted", action="store_true", help="label as a scripted fixture account")
    p.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    p.add_argument("--runtime", default=".runtime")
    p.set_defaults(fn=cmd_add_user)
    p = sub.add_parser("serve", help="run legacy services, OIDC, gateway mock and Workbench")
    p.add_argument("--runtime", default=".runtime")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--public-host", default=None, help="host name browsers use (Compose)")
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("stack-init", help="write the Compose .env and SFTP key (local only)")
    p.set_defaults(fn=cmd_stack_init)
    args = ap.parse_args(argv)
    args.started_utc = utc_now()
    args.start_commit = git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
