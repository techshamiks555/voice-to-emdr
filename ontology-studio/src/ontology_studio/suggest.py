"""Code suggestion: ranked IMDRF device-problem codes for a complaint narrative.

A retrieval baseline for finetune-eval and a tool for the agent. It ranks Annex A concept
documents by keyword, vector or hybrid scores. The evaluation uses openFDA reports from
the test-period partition: narratives are the scrubbed "Description of Event or Problem"
texts and gold codes are the reports' FDA device problem terms mapped to IMDRF codes
through the terminology (silver labels assigned by reporters and FDA staff). Raw results
keep report numbers and codes only, never narrative text.
"""

from __future__ import annotations

import gzip
import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import bootstrap_ci, paired_bootstrap
from ontology_studio.search import (
    QUERY_PREFIX,
    Index,
    concept_rows,
    keyword_scores,
    rrf,
    vector_scores,
)

SEED = 20261120
STRATEGIES = ("keyword", "vector", "hybrid")
DESCRIPTION = "Description of Event or Problem"


def suggest(
    index: Index,
    narrative: str,
    strategy: str,
    *,
    qvec: np.ndarray | None = None,
    k: int = 10,
    annex: str = "A",
) -> list[str]:
    mask = np.array([d.kind == "concept" and d.answer.startswith(annex) for d in index.docs])
    if strategy == "keyword":
        scores = keyword_scores(index, narrative)
    elif qvec is None:
        raise ValueError(f"{strategy} needs a query vector")
    elif strategy == "vector":
        scores = vector_scores(index, qvec)
    else:
        scores = rrf(keyword_scores(index, narrative), vector_scores(index, qvec))
    scores = np.where(mask, scores, -1e12)
    order = np.argsort(-scores, kind="stable")[:k]
    return [index.docs[int(i)].answer for i in order]


def silver_reports(path: Path, store: Any, n: int, seed: int = SEED) -> list[dict[str, Any]]:
    rows = concept_rows(store)
    term_to_code: dict[str, str] = {}
    for code, r in rows.items():
        if code.startswith("A"):
            for label in r.get("prefLabel", []) + r.get("altLabel", []):
                term_to_code.setdefault(label.lower(), code)
    candidates = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            codes = [term_to_code.get(p.lower()) for p in rec["product_problems"]]
            texts = [t["text"] for t in rec["mdr_text"] if t["text_type_code"] == DESCRIPTION]
            if rec["product_problems"] and all(codes) and texts and len(texts[0]) > 40:
                candidates.append(
                    {
                        "report_number": rec["report_number"],
                        "gold": sorted(set(c for c in codes if c)),
                        "narrative": texts[0][:1500],
                    }
                )
    rng = random.Random(seed)
    return rng.sample(candidates, min(n, len(candidates)))


def run_eval(
    index: Index, reports: list[dict[str, Any]], embed_query: Any, out: Path, meta: dict[str, Any]
) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for rep in reports:
            qvec = embed_query(QUERY_PREFIX + rep["narrative"])
            for strategy in STRATEGIES:
                t0 = time.perf_counter()
                got = suggest(index, rep["narrative"], strategy, qvec=qvec, k=10)
                fh.write(
                    json.dumps(
                        {
                            "report_number": rep["report_number"],
                            "gold": rep["gold"],
                            "strategy": strategy,
                            "retrieved": got,
                            "seconds": round(time.perf_counter() - t0, 6),
                            "ontology_version": index.version,
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )


def ledger_rows(raw: Path, module_root: Path, start_id: int = 60) -> list[LedgerRow]:
    lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
    meta, rows = lines[0]["meta"], lines[1:]
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id=meta["snapshot"],
        temperature=0.0,
        seed=SEED,
        config_hash=meta["config_hash"],
        hardware=meta["hardware"],
        raw_file=str(raw.relative_to(module_root)),
        git_commit=meta["git_commit"],
    )
    out = []
    hits: dict[tuple[str, int], np.ndarray] = {}
    nid = start_id
    for strategy in STRATEGIES:
        rs = sorted(
            (r for r in rows if r["strategy"] == strategy), key=lambda r: r["report_number"]
        )
        for k in (1, 5):
            vals = np.array([1.0 if set(r["gold"]) & set(r["retrieved"][:k]) else 0.0 for r in rs])
            hits[(strategy, k)] = vals
            ci = bootstrap_ci(vals, seed=SEED)
            out.append(
                LedgerRow(
                    id=f"OS-L{nid:03d}",
                    metric=f"code suggestion top-{k} hit rate (any silver code), "
                    f"strategy {strategy}, openFDA 2025 Q1 test partition",
                    value=round(ci.estimate, 4),
                    ci_low=round(ci.low, 4),
                    ci_high=round(ci.high, 4),
                    ci_method=ci.method,
                    n=ci.n,
                    raw_row=f'"strategy": "{strategy}"',
                    **common,
                )
            )
            nid += 1
    for k in (1, 5):
        res = paired_bootstrap(hits[("hybrid", k)], hits[("keyword", k)], seed=SEED)
        out.append(
            LedgerRow(
                id=f"OS-L{nid:03d}",
                metric=f"code suggestion top-{k} difference, hybrid minus keyword",
                value=round(res.estimate, 4),
                ci_low=round(res.interval.low, 4),
                ci_high=round(res.interval.high, 4),
                ci_method=res.interval.method,
                n=res.interval.n,
                raw_row='"strategy": "hybrid"',
                notes=f"two-sided bootstrap p = {res.p_value:.4f}",
                **common,
            )
        )
        nid += 1
    return out


def write_ledger(raw: Path, module_root: Path) -> list[LedgerRow]:
    rows = ledger_rows(raw, module_root)
    upsert_rows(module_root / "ledger" / "ledger.jsonl", rows)
    return rows
