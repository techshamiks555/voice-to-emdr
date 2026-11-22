"""Impact analysis before review, and consumer contract checks.

For a change request, report which SHACL shapes, rule-table entries, consumer contracts
(golden tests and other downstream expectations), search-index entries and stored records
it touches. The contract check is the ground truth used to score the impact analysis:
apply a seeded change, run the contracts against the candidate, and compare the
contracts that actually fail with the ones the analysis predicted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyoxigraph as ox
import yaml

from ontology_studio.build import IMDRF, SKOS, V2E
from ontology_studio.changes import (
    AddConcept,
    AddMapping,
    AddShape,
    ChangeRequest,
    DeleteConcept,
    Deprecate,
    Move,
    RemoveAltLabel,
    SetDefinition,
    SetLabel,
)

SYNONYM_SHAPES = [
    "shape-SynonymNotPrefLabel",
    "shape-ConflictingSynonymScopes",
    "shape-SharedExactSynonym",
]

SHAPES_BY_OP = {
    AddConcept: ["shape-ConceptCore", "shape-UniqueNotation", *SYNONYM_SHAPES],
    SetLabel: ["shape-ConceptCore", *SYNONYM_SHAPES],
    RemoveAltLabel: ["shape-ConceptCore", *SYNONYM_SHAPES],
    SetDefinition: ["shape-ConceptCore"],
    Deprecate: ["shape-DeprecationHasReplacement", "shape-ConceptCore"],
    Move: ["shape-NoBroaderCycle", "shape-ConceptCore"],
    AddMapping: ["shape-ConceptCore"],
    DeleteConcept: [
        "shape-ConceptCore",
        "shape-NoBroaderCycle",
        "shape-DeprecationHasReplacement",
        "shape-UniqueNotation",
    ],
    AddShape: ["(new shape)"],
}


@dataclass(frozen=True)
class Expectation:
    contract: str
    code: str
    broader: str | None = None

    @property
    def key(self) -> str:
        return f"{self.contract}:{self.code}"


def load_contracts(folder: Path) -> list[Expectation]:
    out = []
    for path in sorted(folder.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        for e in data["expectations"]:
            out.append(Expectation(contract=path.stem, code=e["code"], broader=e.get("broader")))
    return out


def check_contracts(pack: dict[str, Any], expectations: list[Expectation]) -> dict[str, str]:
    """Failing expectations, keyed by ``contract:code``, with the reason."""
    concepts = pack["concepts"]
    failures = {}
    for e in expectations:
        c = concepts.get(e.code)
        if c is None:
            failures[e.key] = "code missing"
        elif c.get("deprecated"):
            failures[e.key] = "code deprecated"
        elif e.broader and e.broader not in c.get("broader", []):
            failures[e.key] = f"code no longer under {e.broader}"
    return failures


def rule_links(store: ox.Store) -> dict[str, list[str]]:
    """Concept IRI -> rule ids that implement it."""
    q = f"SELECT ?r ?c WHERE {{ ?r <{V2E}implementsConcept> ?c }}"
    out: dict[str, list[str]] = {}
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        out.setdefault(sol["c"].value, []).append(sol["r"].value.rsplit("/", 1)[-1])
    return {k: sorted(v) for k, v in out.items()}


def descendants(store: ox.Store, code: str) -> set[str]:
    q = f"""SELECT ?n WHERE {{ ?c <{SKOS}broader>+ <{IMDRF}{code}> . ?c <{SKOS}notation> ?n }}"""
    return {sol["n"].value for sol in store.query(q, use_default_graph_as_union=True)}  # type: ignore[union-attr]


@dataclass
class ImpactReport:
    codes: list[str]
    shapes: list[str]
    rules: dict[str, list[str]]
    contracts: list[str]
    search_index_entries: int | None
    records: list[str] | None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def analyse(
    cr: ChangeRequest,
    base: ox.Store,
    expectations: list[Expectation],
    *,
    index_docs: Path | None = None,
    record_codes: dict[str, list[str]] | None = None,
) -> ImpactReport:
    codes = set(cr.touched_codes())
    for op in cr.operations:
        if isinstance(op, Move | Deprecate | DeleteConcept):
            codes |= descendants(base, op.code)  # children inherit the change of position
    shapes = sorted({s for op in cr.operations for s in SHAPES_BY_OP[type(op)]})
    links = rule_links(base)
    rules = {
        iri: links[iri]
        for iri in sorted(links)
        if iri.removeprefix(IMDRF) in codes or iri.rsplit(":", 1)[-1] in codes
    }
    # Contracts check existence, deprecation and parent, so only operations that can change
    # those count: label, definition and mapping edits cannot break a contract, and a
    # replacement concept is not itself changed by a deprecation.
    breaking = set()
    for op in cr.operations:
        if isinstance(op, Deprecate | DeleteConcept | Move):
            breaking.add(op.code)
            breaking |= descendants(base, op.code)
    contracts = sorted(
        {
            e.key
            for e in expectations
            if e.code in breaking or (e.broader is not None and e.broader in breaking)
        }
    )
    entries = None
    if index_docs is not None and index_docs.exists():
        entries = sum(
            1
            for line in index_docs.read_text().splitlines()
            if json.loads(line).get("code") in codes
        )
    records = None
    if record_codes is not None:
        records = sorted({rid for code in codes for rid in record_codes.get(code, [])})
    report = ImpactReport(
        codes=sorted(codes),
        shapes=shapes,
        rules=rules,
        contracts=contracts,
        search_index_entries=entries,
        records=records,
    )
    if records is None:
        report.notes.append("stored records not checked: no records database configured")
    if entries is None:
        report.notes.append("search index not checked: no index built for the base release")
    return report
