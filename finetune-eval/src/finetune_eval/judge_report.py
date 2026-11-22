"""Judge report and ledger rows, recomputed offline from raw judge runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from finetune_eval import judge
from finetune_eval.mtbench import Item
from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import (
    bootstrap_ci,
    clopper_pearson,
    correlation_bootstrap_ci,
    paired_bootstrap,
)

SEED = 20261120


def load_raw(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Rows from a checkpointed run file and its metadata from the sibling .meta.json."""
    meta = json.loads(path.with_suffix(".meta.json").read_text())
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return meta, rows


def judge_summary(
    name: str, rows: list[dict[str, Any]], votes: list[dict[str, Any]], items: dict[str, Item]
) -> dict[str, Any]:
    labels = judge.labels_from_rows(name, rows)
    seeds = sorted({s for _, s in labels.final})
    per_seed = {s: {k: w for (k, ss), w in labels.final.items() if ss == s} for s in seeds}
    first = per_seed[seeds[0]]
    agree = judge.agreement(first, votes, SEED)
    stable = [float(all(per_seed[s].get(k) == first[k] for s in seeds)) for k in first]
    pos = judge.position_bias(labels)
    longer, n_long = judge.longer_win_rate(first, items)
    fmt, n_fmt = judge.formatted_win_rate(first, items)
    parse_fail = float(np.mean([r["verdict"] is None for r in rows]))
    return {
        "judge": name,
        "seeds": seeds,
        "items": len(first),
        "agreement": agree,
        "run_to_run_identical": float(np.mean(stable)),
        "run_to_run_identical_count": int(sum(stable)),
        "position": pos,
        "longer_win_rate": (longer, n_long),
        "formatted_win_rate": (fmt, n_fmt),
        "parse_failure_rate": parse_fail,
        "labels": first,
    }


def ledger_rows(
    module_root: Path,
    judges: dict[str, Path],
    votes: list[dict[str, Any]],
    items: dict[str, Item],
    gpt4: dict[str, str] | None,
) -> list[LedgerRow]:
    out: list[LedgerRow] = []
    nid = 1
    summaries = {}

    def add(
        meta: dict[str, Any],
        raw: Path,
        metric: str,
        value: float,
        lo: float | None,
        hi: float | None,
        method: str,
        n: int,
        key: str,
        notes: str = "",
    ) -> None:
        nonlocal nid
        out.append(
            LedgerRow(
                id=f"FE-L{nid:03d}",
                metric=metric,
                value=round(value, 4),
                ci_low=None if lo is None else round(lo, 4),
                ci_high=None if hi is None else round(hi, 4),
                ci_method=method,
                n=n,
                run_date=meta["run_date"],
                model_snapshot_id=meta["snapshot"],
                temperature=0.0,
                seed=SEED,
                config_hash=meta["config_hash"],
                hardware=meta["hardware"],
                raw_file=str(raw.relative_to(module_root)),
                raw_row=key,
                git_commit=meta["git_commit"],
                notes=notes,
            )
        )
        nid += 1

    for name, raw in judges.items():
        meta, rows = load_raw(raw)
        s = judge_summary(name, rows, votes, items)
        summaries[name] = (meta, raw, s)
        a = s["agreement"]
        add(
            meta,
            raw,
            f"judge {name}: Gwet AC2 (quadratic) with MT-Bench human votes, first run",
            a["ac2"].estimate,
            a["ac2"].low,
            a["ac2"].high,
            a["ac2"].method,
            a["n_votes"],
            f'"seed": {s["seeds"][0]}',
        )
        add(
            meta,
            raw,
            f"judge {name}: Krippendorff alpha (ordinal) with MT-Bench human votes, first run",
            a["alpha"].estimate,
            a["alpha"].low,
            a["alpha"].high,
            a["alpha"].method,
            a["n_votes"],
            f'"seed": {s["seeds"][0]}',
        )
        lab = judge.labels_from_rows(name, rows)
        flips = [
            float(w != lab.raw.get((k, sd, True))) for (k, sd, sw), w in lab.raw.items() if not sw
        ]
        ci = bootstrap_ci(np.asarray(flips), seed=SEED)
        add(
            meta,
            raw,
            f"judge {name}: share of verdicts that flip when answer order is swapped",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            '"swap": true',
        )
        stab = clopper_pearson(s["run_to_run_identical_count"], s["items"])
        add(
            meta,
            raw,
            f"judge {name}: share of items with identical verdicts across "
            f"{len(s['seeds'])} runs at temperature 0",
            stab.estimate,
            stab.low,
            stab.high,
            stab.method,
            s["items"],
            '"seed"',
        )
        lv = [float(v) for v in judge.longer_values(s["labels"], items)]
        if lv:
            ci = bootstrap_ci(np.asarray(lv), seed=SEED)
            add(
                meta,
                raw,
                f"judge {name}: share of decided verdicts that pick the longer answer",
                ci.estimate,
                ci.low,
                ci.high,
                ci.method,
                ci.n,
                '"winner"',
            )
    human_long = (
        [
            float(v)
            for v in judge.longer_values(
                judge.human_majority(votes, set(next(iter(summaries.values()))[2]["labels"])), items
            )
        ]
        if summaries
        else []
    )
    if human_long:
        meta, raw, _ = next(iter(summaries.values()))
        ci = bootstrap_ci(np.asarray(human_long), seed=SEED)
        add(
            meta,
            raw,
            "MT-Bench human majority (same items): share of decided verdicts that pick "
            "the longer answer",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            '"item"',
            notes="reference for the judges' length bias; computed from the dataset, no model",
        )
    names = list(summaries)
    if len(names) >= 2:
        (ma, ra, sa), (_, _, sb) = summaries[names[0]], summaries[names[1]]
        keys = sorted(set(sa["labels"]) & set(sb["labels"]))
        truth = judge.human_majority(votes, set(keys))
        dep = judge.error_dependence(sa["labels"], sb["labels"], truth)
        err_a = [float(sa["labels"][k] != truth[k]) for k in keys if k in truth]
        err_b = [float(sb["labels"][k] != truth[k]) for k in keys if k in truth]
        rho = correlation_bootstrap_ci(err_a, err_b, seed=SEED)
        add(
            ma,
            ra,
            f"error correlation between judges {names[0]} and {names[1]} "
            "(against the human majority)",
            rho.estimate,
            rho.low,
            rho.high,
            f"Pearson correlation of error indicators, {rho.method}",
            dep["n_items"],
            '"item"',
            notes=f"effective independent judges for the pair: {dep['effective_judges']:.2f}",
        )
        ca = np.array([float(sa["labels"][k] == truth[k]) for k in keys])
        cb = np.array([float(sb["labels"][k] == truth[k]) for k in keys])
        res = paired_bootstrap(ca, cb, seed=SEED)
        add(
            ma,
            ra,
            f"exact agreement with the human majority, {names[0]} minus {names[1]}",
            res.estimate,
            res.interval.low,
            res.interval.high,
            res.interval.method,
            res.interval.n,
            '"item"',
            notes=f"two-sided bootstrap p = {res.p_value:.4f}",
        )
    if gpt4 is not None and summaries:
        meta, raw, s = next(iter(summaries.values()))
        sub = {k: v for k, v in gpt4.items() if k in s["labels"]}
        a = judge.agreement(sub, votes, SEED)
        add(
            meta,
            raw,
            "reference: published GPT-4 pairwise verdicts (MT-Bench gpt4_pair split), "
            "Gwet AC2 (quadratic) with human votes on the same items",
            a["ac2"].estimate,
            a["ac2"].low,
            a["ac2"].high,
            a["ac2"].method,
            a["n_votes"],
            '"item"',
            notes="verdicts from the dataset, not re-run here",
        )
    return out


def write_item_scores(
    module_root: Path, judges: dict[str, Path], votes: list[dict[str, Any]]
) -> list[Path]:
    """Per item, whether the judge's first-run verdict matches the human majority; derived
    from the raw run and the votes, for the release gate's paired test on the judge."""
    written = []
    for name, raw in judges.items():
        meta, rows = load_raw(raw)
        labels = judge.labels_from_rows(name, rows)
        first_seed = min(s for _, s in labels.final)
        first = {k: w for (k, s), w in labels.final.items() if s == first_seed}
        truth = judge.human_majority(votes, set(first))
        out = module_root / "ledger" / "raw" / f"judge-items-{name}.jsonl"
        lines = [json.dumps({"meta": {**meta, "derived_from": raw.name}}, sort_keys=True)]
        lines += [
            json.dumps({"item": k, "agrees_with_human_majority": first[k] == truth[k]})
            for k in sorted(first)
            if k in truth
        ]
        out.write_text("\n".join(lines) + "\n")
        written.append(out)
    return written


def write_ledger(module_root: Path, rows: list[LedgerRow]) -> None:
    upsert_rows(module_root / "ledger" / "ledger.jsonl", rows)
