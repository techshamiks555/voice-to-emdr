"""Enrichment agent scoring and filing on the synthetic fixture, with a scripted chat."""

import json
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from ontology_studio import enrich
from ontology_studio.search import tokens
from ontology_studio.service import Service
from ontology_studio.studio import Studio


@dataclass
class Reply:
    text: str


def test_normalise_ignores_case_punctuation_and_order():
    assert enrich.normalise("Jam, Mechanical") == enrich.normalise("mechanical-jam")


def test_run_scores_recovery_and_files_requests_for_review(module_root):
    st = Studio(module_root)
    st.init()
    store = st.store_for("0.1.0")
    held = enrich.holdout(store, frac=0.5)
    assert held and all(labels for labels in held.values())
    first = next(iter(held))
    answers = {first: [held[first][0], "something else"]}

    def chat(messages):
        code = messages[1]["content"].split()[1].rstrip(".")
        return Reply(json.dumps({"synonyms": answers.get(code, []), "evidence": "scripted"}))

    texts = ["the device jammed during use", "no therapy was delivered"]
    narratives = (texts, BM25Okapi([tokens(t) for t in texts]))
    raw = module_root / "ledger" / "raw" / "enrich-0.1.0.jsonl"
    meta = {
        "run_date": "2026-11-21T00:00:00Z",
        "config_hash": "0123456789",
        "hardware": "test machine",
        "git_commit": "a3f2df0",
        "snapshot": "ollama/x@sha256:" + "0" * 64 + "#q",
    }
    service = Service(st)
    res = enrich.run(
        store,
        held,
        chat,
        narratives,
        meta["snapshot"],
        "0.1.0",
        raw,
        meta,
        file_request=service.propose,
    )
    row = next(r for r in res if r["code"] == first)
    assert row["recovered"] == 1 and row["matched_proposals"] == 1 and row["proposals"] == 2
    assert row["status"] == "awaiting review"
    assert st.current == "0.1.0"  # filed, never applied
    assert held[first][0] not in raw.read_text()  # no labels in raw results
    rows = {r.id: r for r in enrich.ledger_rows(raw, module_root)}
    assert rows["OS-L090"].n == sum(len(v) for v in held.values())
    assert rows["OS-L091"].value == 0.5
