"""Read tools and change proposals shared by the MCP server and the HTTP API.

Agents and clients can look up concepts, search, run read-only SPARQL, check codes
against the pinned release (the guardrail that rejects out-of-ontology codes in agent
output) and propose changes. Nothing here applies a change: proposals are validated and
queued as "awaiting review", and only a human signature through recordkit can turn one
into a release.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ontology_studio import corpus
from ontology_studio.changes import ChangeRequest
from ontology_studio.search import STRATEGIES, Index, build_index, concept_rows, search
from ontology_studio.studio import Studio

_UPDATE = re.compile(r"\b(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY)\b", re.I)


class Service:
    def __init__(self, studio: Studio, embed: Any = None, chat: Any = None) -> None:
        self.studio = studio
        self.version = studio.current or studio.init()
        self.store = studio.store_for(self.version)
        self.rows = concept_rows(self.store)
        self.embed = embed
        self.chat = chat
        self._index: Index | None = None
        self.paragraphs = (
            {p["paragraph"]: p for p in corpus.load(studio.root / "corpus" / "ecfr-part803.jsonl")}
            if (studio.root / "corpus" / "ecfr-part803.jsonl").exists()
            else {}
        )

    @property
    def index(self) -> Index:
        if self._index is None:
            fn = None
            if self.embed is not None:

                def fn(texts: list[str]) -> Any:
                    return self.embed(texts)

            self._index = build_index(self.store, list(self.paragraphs.values()), self.version, fn)
        return self._index

    def lookup(self, code: str) -> dict[str, Any]:
        row = self.rows.get(code.strip().upper())
        if row is None:
            return {"code": code, "found": False, "ontology_version": self.version}
        return {
            "code": code.upper(),
            "found": True,
            "ontology_version": self.version,
            "pref_label": (row.get("prefLabel") or [None])[0],
            "alt_labels": row.get("altLabel", []),
            "definition": (row.get("definition") or [None])[0],
            "broader": [b.rsplit(":", 1)[-1] for b in row.get("broader", [])],
            "deprecated": "true" in row.get("deprecated", []),
        }

    def check_codes(self, codes: list[str]) -> dict[str, Any]:
        """Guardrail: which proposed codes exist and are current in the pinned release."""
        valid, rejected = [], []
        for c in codes:
            info = self.lookup(c)
            (valid if info["found"] and not info["deprecated"] else rejected).append(c.upper())
        return {"ontology_version": self.version, "valid": valid, "rejected": rejected}

    def search(self, query: str, strategy: str = "keyword", k: int = 10) -> dict[str, Any]:
        if strategy not in STRATEGIES:
            raise ValueError(f"strategy must be one of {STRATEGIES}")
        qvec = None
        if strategy != "keyword":
            if self.embed is None:
                raise ValueError(f"{strategy} search needs the embedding model; use keyword")
            qvec = self.embed(["search_query: " + query])[0]
        res = search(self.index, query, strategy, k=k, qvec=qvec, chat=self.chat)
        return {
            "ontology_version": res.ontology_version,
            "strategy": strategy,
            "chosen": res.chosen,
            "hits": [
                {"answer": h.answer, "score": round(h.score, 6), "doc_id": h.doc_id}
                for h in res.hits
            ],
        }

    def sparql(self, query: str) -> dict[str, Any]:
        if _UPDATE.search(query):
            raise ValueError("read-only endpoint: SPARQL Update is not accepted here")
        res = self.store.query(query, use_default_graph_as_union=True)
        if isinstance(res, bool):
            return {"ontology_version": self.version, "boolean": res}
        variables = [v.value for v in res.variables]  # type: ignore[union-attr]
        rows = [
            {v: (sol[v].value if sol[v] is not None else None) for v in variables} for sol in res
        ]  # type: ignore[union-attr]
        return {"ontology_version": self.version, "variables": variables, "rows": rows[:500]}

    def paragraph(self, paragraph_id: str) -> dict[str, Any]:
        p = self.paragraphs.get(paragraph_id)
        if p is None:
            return {"paragraph": paragraph_id, "found": False}
        return {"found": True, **p}

    def propose(self, request: dict[str, Any]) -> dict[str, Any]:
        """Validate a change request and queue it for human review. Never applies it."""
        cr = ChangeRequest.model_validate(request)
        v = self.studio.validate(cr)
        queue = self.studio.root / ".runtime" / "proposals"
        queue.mkdir(parents=True, exist_ok=True)
        summary = v.summary()
        summary["status"] = "awaiting review" if v.passed else "rejected by gates"
        (queue / f"{cr.cr_id}.json").write_text(
            json.dumps(
                {"change_request": json.loads(cr.model_dump_json()), "validation": summary},
                indent=2,
                default=list,
            )
        )
        return summary

    def proposals(self) -> list[dict[str, Any]]:
        queue = self.studio.root / ".runtime" / "proposals"
        if not queue.exists():
            return []
        return [json.loads(p.read_text()) for p in sorted(queue.glob("*.json"))]


def service_from_env(root: Path | None = None) -> Service:
    return Service(Studio.locate(root))
