"""`fe-eval`: judge validation, preference-data audit, coding evals and serving runs."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from finetune_eval import coding, judge, judge_report, mtbench, prefaudit
from loopkit import hardware
from loopkit.cache import canonical_json
from loopkit.checkpoint import run_items
from loopkit.client import ModelClient
from loopkit.ledger import LedgerRow, upsert_rows, utc_now

# Local judges pinned by Ollama manifest digest (checked 2026-11-20). Two families, neither
# the family of any MT-Bench system under test.
JUDGES = {
    "llama3.2-3b": "ollama/llama3.2:3b@sha256:"
    "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72#Q4_K_M",
    "qwen3-4b": "ollama/qwen3:4b@sha256:"
    "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7#Q4_K_M",
}
SEED = 20261120


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "finetune-eval"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "finetune_eval").exists():
            return cand
    raise SystemExit("run from the finetune-eval folder")


def data_dir(root: Path) -> Path:
    for cand in (root / "data", root.parent / "data"):
        if cand.exists():
            return cand
    return root / "data"


def data_file(root: Path, rel: str) -> Path:
    """A data file from this module's data/ or, inside the umbrella, the shared one."""
    for cand in (root / "data", root.parent / "data"):
        if (cand / rel).exists():
            return cand / rel
    return root / "data" / rel


def git_commit(root: Path) -> str:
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


def meta(args: argparse.Namespace, snapshot: str, config: dict[str, Any]) -> dict[str, Any]:
    return {
        "snapshot": snapshot,
        "config": config,
        "config_hash": __import__("hashlib")
        .sha256(canonical_json(config).encode())
        .hexdigest()[:16],
        "hardware": hardware.summary(use_gpu=False) + "; model calls served by Ollama on CPU",
        "git_commit": args.start_commit,
        "run_date": args.started_utc,
    }


def mtbench_data(root: Path) -> tuple[dict[str, mtbench.Item], list[dict[str, Any]]]:
    return mtbench.load(mtbench.fetch("human", root / "artifacts"))


def cmd_fetch(args: argparse.Namespace) -> int:
    root = module_root()
    for split in mtbench.FILES:
        print(mtbench.fetch(split, root / "artifacts"))
    return 0


def cmd_judge_run(args: argparse.Namespace) -> int:
    root = module_root()
    items, votes = mtbench_data(root)
    keys = mtbench.stratified_sample(items, votes, args.per_stratum, SEED)
    snapshot = JUDGES[args.judge]
    client = ModelClient(snapshot, root / "cache" / f"judge-{args.judge}")
    config = {
        "judge": args.judge,
        "per_stratum": args.per_stratum,
        "seeds": args.seeds,
        "sample_seed": SEED,
        "rubric_sha256": judge.RUBRIC_HASH,
        "items": len(keys),
        "temperature": 0.0,
    }
    raw = root / "ledger" / "raw" / f"judge-{args.judge}.jsonl"
    meta_path = raw.with_suffix(".meta.json")
    if not meta_path.exists():
        raw.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(
            json.dumps(meta(args, snapshot, config), indent=2, sort_keys=True) + "\n"
        )
    # Repeated runs of one prompt go back to back, so the server's prompt cache serves the
    # shared prefix: runs after the first then check decoding determinism at temperature 0
    # without paying for prompt processing again on a CPU-only machine.
    jobs = [(items[k], seed, swap) for k in keys for swap in (False, True) for seed in args.seeds]
    t0 = time.perf_counter()

    def work(job: tuple[mtbench.Item, int, bool]) -> dict[str, Any]:
        item, seed, swap = job
        res = client.chat(
            judge.render(item, swap),
            seed=seed,
            temperature=0.0,
            max_tokens=20,
            json_schema=judge.SCHEMA,
            think=False if "qwen3" in snapshot else None,
            purpose="judge",
        )
        verdict = judge.parse_verdict(res.text)
        return {
            "item": item.key,
            "seed": seed,
            "swap": swap,
            "verdict": verdict,
            "winner": judge.to_winner(verdict, swap),
            "seconds": res.seconds,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
        }

    rows = run_items(jobs, lambda j: f"{j[0].key}|{j[1]}|{int(j[2])}", work, raw)
    secs = time.perf_counter() - t0
    print(f"{args.judge}: {len(rows)} verdicts on {len(keys)} items ({secs:.0f} s)")
    return 0


def cmd_replay_judge(args: argparse.Namespace) -> int:
    """Re-run the first items of a judge run with every reply from the committed cache and
    check the verdicts against the raw file."""
    import os

    os.environ["LOOPKIT_OFFLINE"] = "1"
    root = module_root()
    raw = root / "ledger" / "raw" / f"judge-{args.judge}.jsonl"
    config = json.loads(raw.with_suffix(".meta.json").read_text())["config"]
    recorded = {
        r["item_key"]: r for r in (json.loads(x) for x in raw.read_text().splitlines() if x)
    }
    items, votes = mtbench_data(root)
    keys = mtbench.stratified_sample(items, votes, config["per_stratum"], config["sample_seed"])
    client = ModelClient(JUDGES[args.judge], root / "cache" / f"judge-{args.judge}")
    differ = 0
    for k in keys[: args.items]:
        for swap in (False, True):
            for seed in config["seeds"]:
                res = client.chat(
                    judge.render(items[k], swap),
                    seed=seed,
                    temperature=0.0,
                    max_tokens=20,
                    json_schema=judge.SCHEMA,
                    think=False if "qwen3" in JUDGES[args.judge] else None,
                    purpose="judge",
                )
                verdict = judge.parse_verdict(res.text)
                want = recorded[f"{k}|{seed}|{int(swap)}"]["verdict"]
                differ += verdict != want
                print(f"{k} seed {seed} {'swapped' if swap else 'in order'}: {verdict}")
    n = args.items * 2 * len(config["seeds"])
    print(f"{n - differ} of {n} verdicts match the raw file")
    return 1 if differ else 0


def judge_rows(root: Path) -> list[LedgerRow]:
    items, votes = mtbench_data(root)
    raws = {
        name: root / "ledger" / "raw" / f"judge-{name}.jsonl"
        for name in JUDGES
        if (root / "ledger" / "raw" / f"judge-{name}.jsonl").exists()
    }
    gpt4 = mtbench.gpt4_labels(mtbench.fetch("gpt4_pair", root / "artifacts"))
    judge_report.write_item_scores(root, raws, votes)
    return judge_report.ledger_rows(root, raws, votes, items, gpt4)


def cmd_judge_report(args: argparse.Namespace) -> int:
    root = module_root()
    rows = judge_rows(root)
    judge_report.write_ledger(root, rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def mtbench_pairs(
    items: dict[str, mtbench.Item], votes: list[dict[str, Any]]
) -> list[prefaudit.Pair]:
    pairs = []
    for v in votes:
        if v["winner"] == "tie":
            continue
        it = items[v["item"]]
        a, b = judge.judged_answer(it.messages_a), judge.judged_answer(it.messages_b)
        prompt = [c for r, c in it.messages_a if r == "user"][-1]
        chosen, rejected = (a, b) if v["winner"] == "model_a" else (b, a)
        pairs.append(prefaudit.Pair(prompt, chosen, rejected, v["winner"] == "model_a"))
    return pairs


PREF_KEYS = (
    "chosen_is_longer",
    "chosen_shown_first",
    "chosen_has_list_when_only_one_does",
    "chosen_has_affirmative_opening_when_only_one_does",
    "near_duplicate_pair",
    "refusal_skew_chosen_minus_rejected",
)
PREF_START = {"mtbench-human": 300, "coding-pairs": 320}


def prefaudit_rows(root: Path, dataset: str) -> list[LedgerRow]:
    raw = root / "ledger" / "raw" / f"prefaudit-{dataset}.json"
    if not raw.exists():
        return []
    rec = json.loads(raw.read_text())
    m, rates = rec["meta"], rec["audit"]["rates"]
    rows = []
    for i, key in enumerate(PREF_KEYS):
        iv = rates.get(key)
        if iv is None:
            continue
        rows.append(
            LedgerRow(
                id=f"FE-L{PREF_START[dataset] + i:03d}",
                metric=f"preference audit, {dataset}: {key}",
                value=round(iv["estimate"], 4),
                ci_low=round(iv["low"], 4),
                ci_high=round(iv["high"], 4),
                ci_method=iv["method"],
                n=iv["n"],
                run_date=m["run_date"],
                model_snapshot_id=m["snapshot"],
                temperature=None,
                seed=SEED,
                config_hash=m["config_hash"],
                hardware=m["hardware"],
                raw_file=str(raw.relative_to(root)),
                raw_row=f'"{key}"',
                git_commit=m["git_commit"],
            )
        )
    return rows


def cmd_prefaudit(args: argparse.Namespace) -> int:
    root = module_root()
    out = root / "reports"
    out.mkdir(parents=True, exist_ok=True)
    if args.dataset == "mtbench-human":
        items, votes = mtbench_data(root)
        pairs = mtbench_pairs(items, votes)
        source = (
            "lmsys/mt_bench_human_judgments, human split (CC BY 4.0), non-tie votes; "
            "position = model_a slot"
        )
    else:
        path = root / "data" / "pairs" / "coding-dpo-pairs.jsonl"
        pairs = [prefaudit.Pair(**json.loads(x)) for x in path.read_text().splitlines()]
        source = "synthetic coding preference pairs built by `fe-eval pairs`"
    audit = prefaudit.audit(pairs)
    m = meta(args, "n/a (deterministic code)", {"dataset": args.dataset, "seed": SEED})
    raw = root / "ledger" / "raw" / f"prefaudit-{args.dataset}.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps({"meta": m, "audit": audit.as_dict()}, sort_keys=True) + "\n")
    rows = prefaudit_rows(root, args.dataset)
    upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    (out / f"prefaudit-{args.dataset}.json").write_text(
        json.dumps(audit.as_dict(), indent=2, sort_keys=True) + "\n"
    )
    (out / f"prefaudit-{args.dataset}.md").write_text(prefaudit.card(args.dataset, audit, source))
    print(prefaudit.card(args.dataset, audit, source))
    return 0


CODERS = {
    **JUDGES,
    "qwen3-8b": "ollama/qwen3:8b@sha256:"
    "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41#Q4_K_M",
}
CANDIDATES = "artifacts/candidates-test-2025q1.jsonl"
TEST_DATA = "processed/device-event-2025q1-p8.jsonl.gz"
# Scoring reads only committed artifacts: the candidates (with silver gold codes), the test
# reports that have a narrative, and the concept ids of ontology-studio release 0.1.0.
TEST_REPORTS = "artifacts/coding-test-reports.json"
ONTOLOGY_IDS = "artifacts/ontology-0.1.0-ids.json"


def coding_inputs(root: Path) -> tuple[list[coding.Example], dict[str, Any]]:
    from mdrkit.terminology import find_file, load_terms

    examples = coding.load_examples(root / CANDIDATES, [data_file(root, TEST_DATA)])
    terms = load_terms(find_file(root, root.parent, root / "data", root.parent / "data"))
    nums = [e.report_number for e in examples]
    pinned = root / TEST_REPORTS
    if not pinned.exists():
        pinned.write_text(
            json.dumps({"source": TEST_DATA, "candidates": CANDIDATES, "report_numbers": nums})
            + "\n"
        )
    elif json.loads(pinned.read_text())["report_numbers"] != nums:
        raise SystemExit(f"{TEST_REPORTS} does not match the test data")
    return examples, terms


def cmd_coding_run(args: argparse.Namespace) -> int:
    root = module_root()
    examples, terms = coding_inputs(root)
    examples = examples[: args.n]
    snapshot = CODERS[args.model]
    mode = "structured" if args.structured else "free"
    client = ModelClient(snapshot, root / "cache" / f"coding-{args.model}")
    raw = root / "ledger" / "raw" / f"coding-{args.model}-{mode}.jsonl"
    config = {
        "model": args.model,
        "mode": mode,
        "n": len(examples),
        "candidates": CANDIDATES,
        "candidates_sha256": coding.artifact_sha256(root / CANDIDATES),
        "temperature": 0.0,
        "max_tokens": 60,
    }
    meta_path = raw.with_suffix(".meta.json")
    if not meta_path.exists():
        raw.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(
            json.dumps(meta(args, snapshot, config), indent=2, sort_keys=True) + "\n"
        )

    def work(ex: coding.Example) -> dict[str, Any]:
        res = client.chat(
            coding.prompt(ex, terms),
            temperature=0.0,
            seed=0,
            max_tokens=60,
            json_schema=coding.schema(ex.candidates) if args.structured else None,
            think=False if "qwen3" in snapshot else None,
            purpose="coding",
        )
        codes = coding.parse_codes(res.text)
        return {
            "report_number": ex.report_number,
            "pred": codes or [],
            "parse_ok": codes is not None,
            "seconds": res.seconds,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
        }

    t0 = time.perf_counter()
    rows = run_items(examples, lambda e: e.report_number, work, raw)
    print(f"{args.model} {mode}: {len(rows)} reports ({time.perf_counter() - t0:.0f} s)")
    return 0


def cmd_coding_report(args: argparse.Namespace) -> int:
    from finetune_eval import coding_report

    root = module_root()
    nums = json.loads((root / TEST_REPORTS).read_text())["report_numbers"]
    examples = coding.scoring_examples(root / CANDIDATES, nums)
    rows = coding_report.ledger_rows(root, examples, coding.known_codes(root / ONTOLOGY_IDS))
    coding_report.write(root, rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


TRAIN_DATA = [
    "processed/device-event-2023q2-p7.jsonl.gz",
    "processed/device-event-2023q4-p7.jsonl.gz",
]
TRAIN_CANDIDATES = "artifacts/candidates-train-2023.jsonl"


def cmd_training_data(args: argparse.Namespace) -> int:
    from finetune_eval import trainingdata
    from mdrkit.terminology import find_file, load_terms

    root = module_root()
    terms = load_terms(find_file(root, root.parent, root / "data", root.parent / "data"))
    examples = coding.load_examples(
        root / TRAIN_CANDIDATES, [data_file(root, d) for d in TRAIN_DATA]
    )
    out = root / "data" / "train"
    sft = trainingdata.sft_records(examples, terms)
    pairs = trainingdata.preference_pairs(examples, terms)
    trainingdata.write_jsonl(out / "sft.jsonl", sft)
    trainingdata.write_jsonl(out / "dpo.jsonl", pairs)
    trainingdata.write_jsonl(
        out / "grpo.jsonl",
        [
            {"prompt": r["messages"][:-1], "gold": list(ex.gold)}
            for r, ex in zip(sft, examples, strict=True)
        ],
    )
    (out / "known_codes.json").write_text(json.dumps(sorted(terms)))
    pair_dir = root / "data" / "pairs"
    trainingdata.write_jsonl(pair_dir / "coding-dpo-pairs.jsonl", pairs)
    print(f"{len(sft)} SFT records, {len(pairs)} preference pairs from the 2023 training period")
    return 0


def caft_rows(root: Path) -> list[LedgerRow]:
    import numpy as np

    from loopkit.stats import bootstrap_ci, paired_bootstrap

    raw = root / "ledger" / "raw" / "caft-check.json"
    if not raw.exists():
        return []
    rec = json.loads(raw.read_text())
    m, res = rec["meta"], rec["result"]
    hits, base = np.array(res["hits"], float), np.array(res["hits_base"], float)
    ci = bootstrap_ci(hits, seed=SEED)
    diff = paired_bootstrap(hits, base, seed=SEED)
    common = dict(
        run_date=m["run_date"],
        model_snapshot_id=m["snapshot"],
        temperature=None,
        seed=SEED,
        config_hash=m["config_hash"],
        hardware=m["hardware"],
        raw_file="ledger/raw/caft-check.json",
        git_commit=m["git_commit"],
    )
    return [
        LedgerRow(
            id="FE-L200",
            metric="top-1 code accuracy from manufacturer identity alone, "
            "2023 training period (held-out 20%)",
            value=round(ci.estimate, 4),
            ci_low=round(ci.low, 4),
            ci_high=round(ci.high, 4),
            ci_method=ci.method,
            n=ci.n,
            raw_row='"acc_manufacturer"',
            **common,
        ),
        LedgerRow(
            id="FE-L201",
            metric="manufacturer-only accuracy minus most-frequent-code "
            "accuracy, 2023 training period",
            value=round(diff.estimate, 4),
            ci_low=round(diff.interval.low, 4),
            ci_high=round(diff.interval.high, 4),
            ci_method=diff.interval.method,
            n=diff.interval.n,
            raw_row='"acc_majority"',
            notes=f"most frequent code accuracy {res['acc_majority']:.4f}; "
            f"{res['manufacturers']} manufacturers",
            **common,
        ),
    ]


def cmd_caft_check(args: argparse.Namespace) -> int:
    from finetune_eval import trainingdata
    from mdrkit.terminology import find_file, load_terms

    root = module_root()
    terms = load_terms(find_file(root, root.parent, root / "data", root.parent / "data"))
    code_of = {t.label.lower(): c for c, t in terms.items() if c.startswith("A")}
    res = trainingdata.manufacturer_signal([data_file(root, d) for d in TRAIN_DATA], code_of)
    raw = root / "ledger" / "raw" / "caft-check.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    m = meta(
        args,
        "n/a (deterministic code)",
        {"seed": SEED, "split": "80/20 seeded", "data": TRAIN_DATA},
    )
    raw.write_text(json.dumps({"meta": m, "result": res}, sort_keys=True) + "\n")
    rows = caft_rows(root)
    upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n} {r.notes}")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    """Every row from committed raw files and artifacts: no model, key, network or data."""
    from finetune_eval import coding_report

    root = module_root()
    nums = json.loads((root / TEST_REPORTS).read_text())["report_numbers"]
    examples = coding.scoring_examples(root / CANDIDATES, nums)
    rows = (
        judge_rows(root)
        + prefaudit_rows(root, "mtbench-human")
        + prefaudit_rows(root, "coding-pairs")
        + caft_rows(root)
        + coding_report.ledger_rows(root, examples, coding.known_codes(root / ONTOLOGY_IDS))
    )
    upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fe-eval")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fetch", help="download and check the pinned MT-Bench files")
    p.set_defaults(fn=cmd_fetch)
    p = sub.add_parser("judge-run", help="run one pinned judge on the stratified MT-Bench sample")
    p.add_argument("--judge", choices=list(JUDGES), required=True)
    p.add_argument("--per-stratum", type=int, default=15)
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.set_defaults(fn=cmd_judge_run)
    p = sub.add_parser("replay-judge", help="re-run judge items from the cache, check verdicts")
    p.add_argument("--judge", choices=list(JUDGES), required=True)
    p.add_argument("--items", type=int, default=3)
    p.set_defaults(fn=cmd_replay_judge)
    p = sub.add_parser("judge-report", help="agreement, bias and dependence from raw judge runs")
    p.set_defaults(fn=cmd_judge_report)
    p = sub.add_parser("prefaudit", help="audit a preference dataset and write its card")
    p.add_argument("--dataset", choices=["mtbench-human", "coding-pairs"], default="mtbench-human")
    p.set_defaults(fn=cmd_prefaudit)
    p = sub.add_parser("coding-run", help="run one serving configuration on the coding eval")
    p.add_argument("--model", choices=list(CODERS), required=True)
    p.add_argument("--structured", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--n", type=int, default=100)
    p.set_defaults(fn=cmd_coding_run)
    p = sub.add_parser("coding-report", help="coding scores, serving latency and ledger rows")
    p.set_defaults(fn=cmd_coding_report)
    p = sub.add_parser("training-data", help="build SFT, preference and GRPO data (2023 only)")
    p.set_defaults(fn=cmd_training_data)
    p = sub.add_parser("caft-check", help="does manufacturer identity predict codes in training?")
    p.set_defaults(fn=cmd_caft_check)
    p = sub.add_parser("ledger", help="recompute every ledger row from committed raw files")
    p.set_defaults(fn=cmd_ledger)
    args = ap.parse_args(argv)
    args.started_utc = utc_now()
    args.start_commit = git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
