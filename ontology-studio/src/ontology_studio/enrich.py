"""Enrichment agent: proposes synonyms as change requests, with evidence, for review.

Evaluation: a seeded share of concepts has its alternative labels (the NCIt preferred
terms that differ from the FDA terms) removed before the run. For each of those
concepts the agent sees the code, the preferred label, the definition and up to three
complaint-narrative excerpts that mention the label's words (scrubbed openFDA training
partition), and proposes synonyms. A proposal recovers a held-out synonym when the two
match after normalisation (case, punctuation, word order). Every proposal is filed as an
AI-authored change request and stops at "awaiting review"; none is approved here.

Raw results keep codes, counts and match flags only, never labels or narrative text.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import clopper_pearson
from ontology_studio.search import concept_rows, tokens

SEED = 20261120
SCHEMA = {
    "type": "object",
    "properties": {
        "synonyms": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "evidence": {"type": "string"},
    },
    "required": ["synonyms", "evidence"],
}
SYSTEM = (
    "You help maintain a terminology of medical device problems. Given one concept, propose "
    "up to three alternative names that a reporter or another terminology might use for "
    "exactly this concept, not for a broader or narrower one. If you are not confident, "
    "propose fewer. Reply in JSON."
)


def normalise(label: str) -> str:
    return " ".join(sorted(tokens(label.replace("-", " "))))


def holdout(store: Any, frac: float = 0.1, seed: int = SEED) -> dict[str, list[str]]:
    """Codes whose alternative labels are held out, with those labels."""
    rows = concept_rows(store)
    with_alt = sorted(c for c, r in rows.items() if r.get("altLabel") and r.get("definition"))
    rng = random.Random(seed)
    picked = rng.sample(with_alt, max(1, int(len(with_alt) * frac)))
    return {c: sorted(rows[c]["altLabel"]) for c in sorted(picked)}


def narrative_index(path: Path, limit: int = 5000) -> tuple[list[str], BM25Okapi]:
    texts = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            for t in rec["mdr_text"]:
                if t["text_type_code"] == "Description of Event or Problem" and t["text"]:
                    texts.append(t["text"][:600])
            if len(texts) >= limit:
                break
    return texts, BM25Okapi([tokens(t) for t in texts])


def excerpts(label: str, texts: list[str], bm25: BM25Okapi, k: int = 3) -> list[str]:
    scores = bm25.get_scores(tokens(label))
    order = sorted(range(len(texts)), key=lambda i: -scores[i])[:k]
    return [texts[i][:300] for i in order if scores[i] > 0]


def propose(chat: Any, code: str, pref: str, definition: str, notes: list[str]) -> dict[str, Any]:
    user = f"Concept {code}. Preferred label: {pref}. Definition: {definition}\n" + (
        "Complaint excerpts that may use other words for it:\n" + "\n".join(f"- {n}" for n in notes)
        if notes
        else ""
    )
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
    res = chat(messages)
    try:
        data = json.loads(res.text)
    except json.JSONDecodeError:
        data = {"synonyms": [], "evidence": "unparseable reply"}
    synonyms = [s.strip() for s in data.get("synonyms", []) if isinstance(s, str) and s.strip()]
    prompt_hash = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()
    return {
        "synonyms": synonyms[:3],
        "evidence": str(data.get("evidence", ""))[:300],
        "prompt_sha256": prompt_hash,
        "parse_ok": "unparseable" not in str(data.get("evidence")),
    }


def run(
    store: Any,
    held: dict[str, list[str]],
    chat: Any,
    narratives: tuple[list[str], BM25Okapi],
    snapshot: str,
    base_release: str,
    out: Path,
    meta: dict[str, Any],
    file_request: Any | None = None,
) -> list[dict[str, Any]]:
    rows = concept_rows(store)
    texts, bm25 = narratives
    results = []
    for code, held_labels in held.items():
        pref = rows[code]["prefLabel"][0]
        definition = rows[code]["definition"][0]
        notes = excerpts(pref, texts, bm25)
        p = propose(chat, code, pref, definition, notes)
        own = {normalise(pref)}
        proposals = [s for s in p["synonyms"] if normalise(s) not in own]
        held_norm = {normalise(h) for h in held_labels}
        matched = [normalise(s) in held_norm for s in proposals]
        recovered = len({normalise(s) for s in proposals} & held_norm)
        status = "no proposal"
        if proposals and file_request is not None:
            cr = {
                "cr_id": f"cr-enrich-{code.lower()}",
                "base_release": base_release,
                "author_id": "ai:enrichment-agent",
                "author_type": "ai",
                "model_snapshot_id": snapshot,
                "prompt_sha256": p["prompt_sha256"],
                "rationale": "Synonym candidates proposed by the enrichment agent from the "
                "definition and complaint narratives.",
                "evidence": [{"source": "enrichment agent", "quote": p["evidence"][:200]}],
                "operations": [
                    {"op": "set_label", "code": code, "label": s, "kind": "alt"} for s in proposals
                ],
            }
            status = file_request(cr)["status"]
        results.append(
            {
                "code": code,
                "held_out": len(held_labels),
                "proposals": len(proposals),
                "matched_proposals": sum(matched),
                "recovered": recovered,
                "excerpts": len(notes),
                "parse_ok": p["parse_ok"],
                "status": status,
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"meta": meta}, sort_keys=True)
        + "\n"
        + "".join(json.dumps(r, sort_keys=True) + "\n" for r in results)
    )
    return results


def ledger_rows(raw: Path, module_root: Path) -> list[LedgerRow]:
    lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
    meta, res = lines[0]["meta"], lines[1:]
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
    held = sum(r["held_out"] for r in res)
    recovered = sum(r["recovered"] for r in res)
    proposals = sum(r["proposals"] for r in res)
    matched = sum(r["matched_proposals"] for r in res)
    rec = clopper_pearson(recovered, held)
    out = [
        LedgerRow(
            id="OS-L090",
            metric="enrichment recall: held-out synonyms recovered",
            value=round(rec.estimate, 4),
            ci_low=round(rec.low, 4),
            ci_high=round(rec.high, 4),
            ci_method=rec.method,
            n=held,
            raw_row='"held_out"',
            **common,
        )
    ]
    if proposals:
        prec = clopper_pearson(matched, proposals)
        out.append(
            LedgerRow(
                id="OS-L091",
                metric="enrichment precision: proposals that match a "
                "held-out synonym (exact after normalisation)",
                value=round(prec.estimate, 4),
                ci_low=round(prec.low, 4),
                ci_high=round(prec.high, 4),
                ci_method=prec.method,
                n=proposals,
                raw_row='"proposals"',
                **common,
            )
        )
    return out


def write_ledger(raw: Path, module_root: Path) -> list[LedgerRow]:
    rows = ledger_rows(raw, module_root)
    upsert_rows(module_root / "ledger" / "ledger.jsonl", rows)
    return rows
