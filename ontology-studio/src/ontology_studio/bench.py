"""Search benchmark: deterministic questions, cached runs, and ledger rows.

Questions and gold answers are derived deterministically from the ontology release and
the regulation corpus (seeded sampling):

- ``definition``: a concept's definition; gold is the concept code.
- ``parent``: "broader category of <label>"; gold is the parent code.
- ``regulation``: one of the project's own concept definitions or a triage rule title;
  gold is the set of Part 803 paragraphs it cites.
- ``crosswalk``: "which IMDRF code matches FDA <subset> code <n>"; gold is the IMDRF code.

Raw results hold question IDs, gold IDs and retrieved IDs only (no question text and no
term labels), so they can be committed. Ledger rows are recomputed from them offline.
"""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from loopkit import hardware
from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import bootstrap_ci, latency_percentiles, paired_bootstrap
from ontology_studio.search import (
    QUERY_PREFIX,
    STRATEGIES,
    SUBSET_TITLE,
    Index,
    concept_rows,
    fda_crosswalk,
    recall_at,
    reciprocal_rank,
    rule_facts,
    search,
    split_citations,
)

SEED = 20261120
OWN_DEFS = """SELECT ?def ?cite WHERE {
  ?c <http://www.w3.org/2004/02/skos/core#definition> ?def ;
     <urn:v2e:onto:citesParagraph> ?cite . }"""


@dataclass(frozen=True)
class Question:
    qid: str
    qtype: str
    text: str
    gold: tuple[str, ...]


def _qid(qtype: str, text: str, gold: tuple[str, ...]) -> str:
    return hashlib.sha256(f"{qtype}\0{text}\0{'|'.join(gold)}".encode()).hexdigest()[:12]


def expand_gold(cites: list[str], paragraph_ids: list[str]) -> tuple[str, ...]:
    out = []
    for c in cites:
        out += [p for p in paragraph_ids if p == c or p.startswith(c + "(")]
    return tuple(sorted(set(out)))


def make_questions(
    store: Any, paragraphs: list[dict[str, str]], n_per_type: int = 200, seed: int = SEED
) -> list[Question]:
    rng = random.Random(seed)
    rows = concept_rows(store)
    qs: list[Question] = []
    defs = [(c, r["definition"][0]) for c, r in sorted(rows.items()) if r.get("definition")]
    counts = defaultdict(int)
    for _, d in defs:
        counts[d] += 1
    defs = [(c, d) for c, d in defs if counts[d] == 1]
    for code, text in rng.sample(defs, min(n_per_type, len(defs))):
        qs.append(Question(_qid("definition", text, (code,)), "definition", text, (code,)))
    parents = [
        (c, r["prefLabel"][0], r["broader"][0].rsplit(":", 1)[-1])
        for c, r in sorted(rows.items())
        if r.get("broader") and r.get("prefLabel")
    ]
    for _code, label, parent in rng.sample(parents, min(n_per_type, len(parents))):
        text = f"broader category of {label}"
        qs.append(Question(_qid("parent", text, (parent,)), "parent", text, (parent,)))
    pids = [p["paragraph"] for p in paragraphs]
    for sol in store.query(OWN_DEFS, use_default_graph_as_union=True):
        text, cite = sol["def"].value, sol["cite"].value
        gold = expand_gold(split_citations(cite), pids)
        if gold:
            qs.append(Question(_qid("regulation", text, gold), "regulation", text, gold))
    for _rid, label, cite, _ in rule_facts(store):
        gold = expand_gold(split_citations(cite), pids)
        if gold:
            qs.append(Question(_qid("regulation", label, gold), "regulation", label, gold))
    walk = fda_crosswalk(store)
    for code, subset, fcode, _ in rng.sample(walk, min(n_per_type, len(walk))):
        text = f"Which IMDRF code matches FDA {SUBSET_TITLE.get(subset, subset)} code {fcode}?"
        qs.append(Question(_qid("crosswalk", text, (code,)), "crosswalk", text, (code,)))
    return sorted(set(qs), key=lambda q: (q.qtype, q.qid))


def git_commit(cwd: Path) -> str:
    out = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", "src"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return out + ("+dirty" if dirty else "") if out else "unknown"


def run_benchmark(
    index: Index,
    questions: list[Question],
    embed_query: Any,
    chat: Any,
    out: Path,
    meta: dict[str, Any],
    runs: int = 1,
) -> list[dict[str, Any]]:
    """Run every strategy on every question; append one raw row per question and strategy."""
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with out.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for run in range(runs):
            for q in questions:
                qvec = embed_query(QUERY_PREFIX + q.text)
                for strategy in STRATEGIES:
                    res = search(index, q.text, strategy, k=10, qvec=qvec, chat=chat)
                    row = {
                        "run": run,
                        "qid": q.qid,
                        "qtype": q.qtype,
                        "strategy": strategy,
                        "gold": list(q.gold),
                        "retrieved": res.answers(10),
                        "seconds": round(res.seconds, 6),
                        "chosen": res.chosen,
                        "ontology_version": res.ontology_version,
                    }
                    fh.write(json.dumps(row, sort_keys=True) + "\n")
                    rows.append(row)
    return rows


def load_raw(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return lines[0]["meta"], lines[1:]


def ledger_rows(raw: Path, module_root: Path, start_id: int = 10) -> list[LedgerRow]:
    meta, rows = load_raw(raw)
    rel = str(raw.relative_to(module_root))
    first = [r for r in rows if r["run"] == 0]
    by_strategy: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in first:
        by_strategy[r["strategy"]].append(r)
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id=meta["snapshot"],
        temperature=0.0,
        seed=meta["seed"],
        config_hash=meta["config_hash"],
        hardware=meta["hardware"],
        raw_file=rel,
        git_commit=meta["git_commit"],
    )
    out: list[LedgerRow] = []
    next_id = start_id

    def add(
        metric: str,
        value: float,
        lo: float | None,
        hi: float | None,
        method: str,
        n: int,
        key: str,
        unit: str = "",
        notes: str = "",
    ) -> None:
        nonlocal next_id
        out.append(
            LedgerRow(
                id=f"OS-L{next_id:03d}",
                metric=metric,
                value=round(value, 4),
                ci_low=None if lo is None else round(lo, 4),
                ci_high=None if hi is None else round(hi, 4),
                ci_method=method,
                n=n,
                raw_row=key,
                unit=unit,
                notes=notes,
                **common,
            )
        )
        next_id += 1

    recall: dict[str, np.ndarray] = {}
    order = None
    for strategy in STRATEGIES:
        rs = sorted(by_strategy[strategy], key=lambda r: (r["qtype"], r["qid"]))
        order = order or [r["qid"] for r in rs]
        vals = np.array([recall_at(r["retrieved"], r["gold"], 5) for r in rs])
        recall[strategy] = vals
        ci = bootstrap_ci(vals, seed=SEED)
        add(
            f"search recall@5, all question types, strategy {strategy}",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            f'"strategy": "{strategy}"',
        )
        mrr = np.array([reciprocal_rank(r["retrieved"], r["gold"]) for r in rs])
        ci = bootstrap_ci(mrr, seed=SEED)
        add(
            f"search MRR@10, all question types, strategy {strategy}",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            f'"strategy": "{strategy}"',
        )
    qtypes = sorted({r["qtype"] for r in first})
    for qtype in qtypes:
        for strategy in STRATEGIES:
            rs = [r for r in by_strategy[strategy] if r["qtype"] == qtype]
            vals = np.array([recall_at(r["retrieved"], r["gold"], 5) for r in rs])
            ci = bootstrap_ci(vals, seed=SEED)
            add(
                f"search recall@5, {qtype} questions, strategy {strategy}",
                ci.estimate,
                ci.low,
                ci.high,
                ci.method,
                ci.n,
                f'"qtype": "{qtype}"',
            )
    for a, b in (
        ("hybrid", "keyword"),
        ("hybrid", "vector"),
        ("graph", "hybrid"),
        ("hypergraph", "hybrid"),
        ("agentic", "hybrid"),
        ("agentic", "keyword"),
    ):
        res = paired_bootstrap(recall[a], recall[b], seed=SEED)
        add(
            f"search recall@5 difference, {a} minus {b}, all questions",
            res.estimate,
            res.interval.low,
            res.interval.high,
            res.interval.method,
            res.interval.n,
            f'"strategy": "{a}"',
            notes=f"two-sided bootstrap p = {res.p_value:.4f}",
        )
    for strategy in STRATEGIES:
        runs: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            # The agentic strategy's first run includes a live LLM call per question; later
            # runs replay that call from the cache, so only the first run is a fair timing.
            if r["strategy"] == strategy and (strategy != "agentic" or r["run"] == 0):
                runs[r["run"]].append(r["seconds"] * 1000)
        lat = latency_percentiles(list(runs.values()), seed=SEED)
        for q in (50.0, 95.0):
            ci = lat[q]
            add(
                f"retrieval latency p{int(q)}, strategy {strategy} (query vector cached, "
                f"concurrency 1{', includes a live LLM call' if strategy == 'agentic' else ''})",
                ci.estimate,
                ci.low,
                ci.high,
                ci.method,
                ci.n,
                f'"strategy": "{strategy}"',
                unit="ms",
            )
    return out


def write_ledger(raw: Path, module_root: Path, start_id: int = 10) -> list[LedgerRow]:
    rows = ledger_rows(raw, module_root, start_id)
    upsert_rows(module_root / "ledger" / "ledger.jsonl", rows)
    return rows


def bench_meta(
    snapshot: str,
    config: dict[str, Any],
    module_root: Path,
    run_date: str,
    commit: str | None = None,
) -> dict[str, Any]:
    return {
        "snapshot": snapshot,
        "seed": SEED,
        "config_hash": hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16],
        "config": config,
        # The GPU is listed only when a step really ran on it; this build's model calls
        # ran on CPU because CUDA initialisation failed (see DECISIONS.md).
        "hardware": hardware.summary(use_gpu=False)
        + ("; model calls served by Ollama on CPU" if snapshot.startswith("ollama/") else ""),
        "git_commit": commit or git_commit(module_root),
        "run_date": run_date,
    }


def compare_runs(committed: Path, replay: Path) -> dict[str, Any]:
    """Compare a replay with the committed run: identical retrieval, and recall@5 per strategy."""
    _, a = load_raw(committed)
    _, b = load_raw(replay)
    old = {(r["qid"], r["strategy"]): r["retrieved"] for r in a if r["run"] == 0}
    new = {(r["qid"], r["strategy"]): r for r in b if r["run"] == 0}
    same = sum(1 for k, r in new.items() if old.get(k) == r["retrieved"])
    recall: dict[str, list[float]] = defaultdict(list)
    for r in new.values():
        recall[r["strategy"]].append(recall_at(r["retrieved"], r["gold"], 5))
    return {
        "rows": len(new),
        "identical_share": same / len(new) if new else 0.0,
        "recall_at_5": {s: round(float(np.mean(v)), 4) for s, v in sorted(recall.items())},
    }
