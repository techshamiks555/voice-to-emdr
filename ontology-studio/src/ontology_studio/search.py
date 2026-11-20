"""Search over a pinned ontology release and the Part 803 regulation text.

Documents are of three kinds: concepts (preferred and alternative labels), regulation
paragraphs, and n-ary facts (one per terminology row, linking an IMDRF code, an FDA code
in its subset and an NCIt code; one per triage rule, linking the rule, the paragraphs it
cites and the concepts it implements). Every strategy searches all documents and maps
hits to answer IDs (concept codes or paragraph IDs), so they are compared on the same
footing. Every result carries the ontology version.

Strategies:

- ``keyword``: BM25 (vectorless).
- ``vector``: cosine similarity of nomic-embed-text embeddings (task prefixes as its model
  card recommends), through the loopkit client so every embedding is cached.
- ``hybrid``: reciprocal rank fusion of keyword and vector.
- ``graph``: a GraphRAG-style variant without LLM-built summaries: hybrid seeds expanded
  over the SKOS graph (broader, narrower, related, mappings) with personalised PageRank.
- ``hypergraph``: a HyperGraphRAG-style variant: n-ary facts are hyperedges; entities and
  hyperedges are retrieved, then expanded in both directions before scoring answers.
- ``agentic``: an LLM reads the question and picks one of the strategies above.

The GraphRAG and HyperGraphRAG variants are simplified re-implementations for this
ontology, not the official code of either paper.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pyoxigraph as ox
from rank_bm25 import BM25Okapi

from ontology_studio.build import DCT, IMDRF, SKOS, SUBSET_SHORT, V2E

STRATEGIES = ("keyword", "vector", "hybrid", "graph", "hypergraph", "agentic")
SUBSET_TITLE = {v: k for k, v in SUBSET_SHORT.items()}
_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@dataclass(frozen=True)
class Doc:
    doc_id: str
    kind: str
    text: str
    answer: str
    entities: tuple[str, ...] = ()


@dataclass
class Hit:
    answer: str
    score: float
    doc_id: str


@dataclass
class SearchResult:
    query: str
    strategy: str
    ontology_version: str
    hits: list[Hit]
    seconds: float
    chosen: str | None = None

    def answers(self, k: int = 10) -> list[str]:
        return [h.answer for h in self.hits[:k]]


def concept_rows(store: ox.Store) -> dict[str, dict[str, Any]]:
    q = f"""SELECT ?code ?p ?o WHERE {{
        ?c <{SKOS}notation> ?code ; a <{SKOS}Concept> ; ?p ?o .
        FILTER(STRSTARTS(STR(?c), "{IMDRF}"))
        FILTER(?p IN (<{SKOS}prefLabel>, <{SKOS}altLabel>, <{SKOS}definition>, <{SKOS}broader>,
                      <{SKOS}exactMatch>, <{SKOS}closeMatch>, <{SKOS}related>,
                      <http://www.w3.org/2002/07/owl#deprecated>)) }}"""
    rows: dict[str, dict[str, Any]] = defaultdict(lambda: defaultdict(list))
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        rows[sol["code"].value][sol["p"].value.rsplit("#", 1)[-1]].append(sol["o"].value)
    return {k: dict(v) for k, v in rows.items()}


def fda_crosswalk(store: ox.Store) -> list[tuple[str, str, str, str]]:
    """(imdrf code, FDA subset short name, FDA code, NCIt code) for every terminology row."""
    q = f"""SELECT ?code ?fda ?fcode ?ncit WHERE {{
        ?c <{SKOS}notation> ?code ; <{SKOS}exactMatch> ?fda , ?ncit .
        ?fda <{SKOS}notation> ?fcode .
        FILTER(STRSTARTS(STR(?c), "{IMDRF}"))
        FILTER(STRSTARTS(STR(?fda), "urn:v2e:fda:"))
        FILTER(CONTAINS(STR(?ncit), "Thesaurus.owl#")) }}"""
    out = []
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        subset = sol["fda"].value.removeprefix("urn:v2e:fda:").split("/")[0]
        out.append(
            (sol["code"].value, subset, sol["fcode"].value, sol["ncit"].value.rsplit("#", 1)[-1])
        )
    return sorted(out)


def rule_facts(store: ox.Store) -> list[tuple[str, str, str, list[str]]]:
    q = f"""SELECT ?r ?label ?cite ?concept WHERE {{
        ?r a <{V2E}TriageRule> ; <http://www.w3.org/2000/01/rdf-schema#label> ?label ;
           <{V2E}citesParagraph> ?cite .
        OPTIONAL {{ ?r <{V2E}implementsConcept> ?concept }} }}"""
    acc: dict[str, dict[str, Any]] = {}
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        rid = sol["r"].value.rsplit("/", 1)[-1]
        e = acc.setdefault(
            rid, {"label": sol["label"].value, "cite": sol["cite"].value, "concepts": set()}
        )
        if sol["concept"] is not None:
            e["concepts"].add(sol["concept"].value.removeprefix(V2E))
    return sorted((k, v["label"], v["cite"], sorted(v["concepts"])) for k, v in acc.items())


def split_citations(cite: str) -> list[str]:
    """'21 CFR 803.50(a)(1); 803.3(c)' -> ['21 CFR 803.50(a)(1)', '21 CFR 803.3(c)']."""
    out = []
    for part in cite.split(";"):
        m = re.search(r"(803\.\d+(?:\([a-z0-9]+\))*)", part)
        if m:
            out.append(f"21 CFR {m.group(1)}")
    return out


def build_docs(store: ox.Store, paragraphs: list[dict[str, str]]) -> list[Doc]:
    docs: list[Doc] = []
    for code, row in sorted(concept_rows(store).items()):
        labels = row.get("prefLabel", []) + row.get("altLabel", [])
        if not labels:
            continue
        docs.append(Doc(f"concept:{code}", "concept", "; ".join(labels), code))
    for p in paragraphs:
        docs.append(Doc(f"paragraph:{p['paragraph']}", "paragraph", p["text"], p["paragraph"]))
    labels = {c: (r.get("prefLabel") or [""])[0] for c, r in concept_rows(store).items()}
    for code, subset, fcode, ncit in fda_crosswalk(store):
        text = (
            f"IMDRF code {code} ({labels.get(code, '')}) matches FDA "
            f"{SUBSET_TITLE.get(subset, subset)} code {fcode} and NCIt {ncit}"
        )
        docs.append(
            Doc(
                f"fact:term:{code}",
                "fact",
                text,
                code,
                (f"imdrf:{code}", f"fda:{subset}:{fcode}", f"ncit:{ncit}"),
            )
        )
    for rid, label, cite, concepts in rule_facts(store):
        cites = split_citations(cite)
        text = f"Triage rule {rid}: {label}. Cites {cite}."
        docs.append(
            Doc(
                f"fact:rule:{rid}",
                "fact",
                text,
                cites[0] if cites else rid,
                (f"rule:{rid}", *(f"para:{c}" for c in cites), *(f"own:{c}" for c in concepts)),
            )
        )
    return docs


@dataclass
class Index:
    version: str
    docs: list[Doc]
    vectors: np.ndarray | None = None
    edges: dict[str, set[str]] = field(default_factory=dict)
    bm25: BM25Okapi | None = None
    by_entity: dict[str, list[int]] = field(default_factory=dict)
    pos: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.bm25 = BM25Okapi([tokens(d.text) for d in self.docs])
        self.pos = {d.doc_id: i for i, d in enumerate(self.docs)}
        for i, d in enumerate(self.docs):
            for e in d.entities:
                self.by_entity.setdefault(e, []).append(i)

    def save_docs(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(
                json.dumps({"doc_id": d.doc_id, "kind": d.kind, "code": d.answer}) + "\n"
                for d in self.docs
            )
        )


def concept_edges(store: ox.Store) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = defaultdict(set)
    for code, row in concept_rows(store).items():
        for target in row.get("broader", []) + row.get("related", []):
            if target.startswith(IMDRF):
                other = target.removeprefix(IMDRF)
                edges[code].add(other)
                edges[other].add(code)
    return dict(edges)


DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


def build_index(
    store: ox.Store,
    paragraphs: list[dict[str, str]],
    version: str,
    embed: Callable[[list[str]], np.ndarray] | None,
) -> Index:
    docs = build_docs(store, paragraphs)
    vectors = None
    if embed is not None:
        vectors = _normalise(embed([DOC_PREFIX + d.text for d in docs]))
    return Index(version=version, docs=docs, vectors=vectors, edges=concept_edges(store))


def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


def _to_hits(index: Index, scores: np.ndarray, k: int) -> list[Hit]:
    order = np.argsort(-scores, kind="stable")
    seen: dict[str, Hit] = {}
    for i in order:
        if scores[i] <= -1e9:
            break
        d = index.docs[int(i)]
        if d.answer not in seen:
            seen[d.answer] = Hit(d.answer, float(scores[i]), d.doc_id)
        if len(seen) >= k:
            break
    return list(seen.values())


def keyword_scores(index: Index, query: str) -> np.ndarray:
    assert index.bm25 is not None
    return np.asarray(index.bm25.get_scores(tokens(query)), dtype=np.float64)


def vector_scores(index: Index, qvec: np.ndarray) -> np.ndarray:
    if index.vectors is None:
        raise RuntimeError("index has no vectors")
    q = qvec / (np.linalg.norm(qvec) or 1.0)
    return np.asarray(index.vectors @ q, dtype=np.float64)


def rrf(*rankings: np.ndarray, k: int = 60) -> np.ndarray:
    total = np.zeros_like(rankings[0])
    for scores in rankings:
        ranks = np.empty(len(scores))
        ranks[np.argsort(-scores, kind="stable")] = np.arange(1, len(scores) + 1)
        total += 1.0 / (k + ranks)
    return total


def graph_expand(
    index: Index, base: np.ndarray, seeds: int = 5, alpha: float = 0.5, iterations: int = 20
) -> np.ndarray:
    """Personalised PageRank over concept edges, seeded by the top base documents."""
    concept_pos = {d.answer: i for i, d in enumerate(index.docs) if d.kind == "concept"}
    top = [int(i) for i in np.argsort(-base, kind="stable")[: seeds * 3]]
    seed_codes = [index.docs[i].answer for i in top if index.docs[i].kind == "concept"][:seeds]
    if not seed_codes:
        return base
    personal = {c: 1.0 / len(seed_codes) for c in seed_codes}
    rank = dict(personal)
    for _ in range(iterations):
        nxt: dict[str, float] = defaultdict(float)
        for c, v in rank.items():
            nbrs = index.edges.get(c, set())
            for n in nbrs:
                nxt[n] += (1 - alpha) * v / len(nbrs)
        for c, v in personal.items():
            nxt[c] += alpha * v
        rank = dict(nxt)
    out = base.copy()
    scale = float(np.max(base)) if np.max(base) > 0 else 1.0
    for code, v in rank.items():
        if code in concept_pos:
            i = concept_pos[code]
            out[i] = max(out[i], scale * v * 2.0) if code not in personal else out[i] + scale * v
    return out


def hypergraph_scores(index: Index, base: np.ndarray, top_edges: int = 10) -> np.ndarray:
    """Retrieve hyperedges and entities, then expand both ways before scoring answers."""
    out = base.copy()
    ranked = [int(i) for i in np.argsort(-base, kind="stable")[:50]]
    facts = [i for i in ranked if index.docs[i].kind == "fact"][:top_edges]
    entities: dict[str, float] = defaultdict(float)
    for rank, i in enumerate(facts):
        for e in index.docs[i].entities:
            entities[e] += 1.0 / (rank + 1)
    for i in ranked:
        d = index.docs[i]
        if d.kind == "concept":
            entities[f"imdrf:{d.answer}"] += 0.5
        elif d.kind == "paragraph":
            entities[f"para:{d.answer}"] += 0.5
    scale = float(np.max(base)) if np.max(base) > 0 else 1.0
    for e, w in entities.items():
        for i in index.by_entity.get(e, []):
            out[i] += scale * 0.2 * w
        kind, _, value = e.partition(":")
        target = {"imdrf": f"concept:{value}", "para": f"paragraph:{value}"}.get(kind)
        if target and target in index.pos:
            out[index.pos[target]] += scale * 0.3 * w
    return out


AGENT_PROMPT = (
    "You choose a retrieval strategy for a question about a medical-device problem "
    "terminology and US medical device reporting regulations. Strategies: keyword (exact "
    "words and codes), vector (meaning of a description), hybrid (both), graph (questions "
    "about parent or broader categories), hypergraph (questions linking codes across code "
    "systems, or rules to paragraphs). Answer with one word: the strategy name."
)


def choose_strategy(question: str, chat: Callable[[list[dict[str, str]]], str]) -> str:
    reply = (
        chat([{"role": "system", "content": AGENT_PROMPT}, {"role": "user", "content": question}])
        .strip()
        .lower()
    )
    for name in ("hypergraph", "hybrid", "keyword", "vector", "graph"):
        if name in reply:
            return name
    return "hybrid"


def search(
    index: Index,
    query: str,
    strategy: str,
    *,
    k: int = 10,
    qvec: np.ndarray | None = None,
    chat: Callable[[list[dict[str, str]]], str] | None = None,
) -> SearchResult:
    t0 = time.perf_counter()
    chosen = None
    if strategy == "agentic":
        if chat is None:
            raise ValueError("the agentic strategy needs a chat function")
        chosen = choose_strategy(query, chat)
        strategy_used = chosen
    else:
        strategy_used = strategy
    if strategy_used == "keyword":
        scores = keyword_scores(index, query)
    else:
        if qvec is None:
            raise ValueError(f"{strategy_used} needs a query vector")
        vec = vector_scores(index, qvec)
        if strategy_used == "vector":
            scores = vec
        else:
            fused = rrf(keyword_scores(index, query), vec)
            if strategy_used == "hybrid":
                scores = fused
            elif strategy_used == "graph":
                scores = graph_expand(index, fused)
            elif strategy_used == "hypergraph":
                scores = hypergraph_scores(index, fused)
            else:
                raise ValueError(f"unknown strategy {strategy_used}")
    hits = _to_hits(index, scores, k)
    return SearchResult(query, strategy, index.version, hits, time.perf_counter() - t0, chosen)


def recall_at(retrieved: list[str], gold: list[str], k: int) -> float:
    if not gold:
        return math.nan
    top = set(retrieved[:k])
    return 1.0 if any(g in top for g in gold) else 0.0


def reciprocal_rank(retrieved: list[str], gold: list[str]) -> float:
    for i, r in enumerate(retrieved, 1):
        if r in gold:
            return 1.0 / i
    return 0.0


def index_docs_path(root: Path, version: str) -> Path:
    return root / ".runtime" / "index" / version / "docs.jsonl"


__all__ = ["DCT", "STRATEGIES", "Index", "SearchResult", "build_index", "search"]
