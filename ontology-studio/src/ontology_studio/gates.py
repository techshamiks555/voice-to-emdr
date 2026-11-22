"""Deterministic gates every build and every change request must pass.

1. SHACL: the shapes in ``shapes/ontology.shacl.ttl`` and ``shapes/synonyms.shacl.ttl``
   over the union of all graphs (pySHACL in advanced mode for the SPARQL-based
   constraints). Warning-severity results are surfaced but do not fail the gate.
2. Reasoner: OWL 2 RL closure (owlrl) over the OWL-modelled part of the ontology (the
   project's own 21 CFR 803 classes and any OWL axioms); any inconsistency fails. The
   SKOS terminology is checked by SHACL, not by the reasoner.
3. Immutable IDs: no concept present in the base release may disappear, and no concept
   may change its notation.
4. References: a concept that a rule, the device-risk table, a golden test or a stored
   record uses may not be deprecated without a replacement (deletion is already blocked
   by the ID gate).
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from importlib import resources

import owlrl
import pyoxigraph as ox
import pyshacl
import rdflib

from ontology_studio.build import IMDRF, OWL, RDF, SKOS, V2E

AGENT_ERROR = rdflib.URIRef("http://www.daml.org/2002/03/agents/agent-ont#error")


@dataclass
class GateReport:
    passed: bool
    failures: dict[str, list[str]] = field(default_factory=dict)
    warnings: dict[str, list[str]] = field(default_factory=dict)

    def add(self, gate: str, message: str) -> None:
        self.failures.setdefault(gate, []).append(message)
        self.passed = False

    def warn(self, gate: str, message: str) -> None:
        self.warnings.setdefault(gate, []).append(message)


SHAPES_PREFIX = "urn:v2e:graph:shapes/"


def union_graph(
    store: ox.Store, *, predicate_filter: set[str] | None = None, shapes: bool = False
) -> rdflib.Graph:
    """Quads of the store as one rdflib graph: the data graphs, or with ``shapes=True``
    only the shape graphs added by approved change requests."""
    buf = io.BytesIO()
    store.dump(buf, format=ox.RdfFormat.N_QUADS)
    ds = rdflib.Dataset()
    ds.parse(data=buf.getvalue().decode("utf-8"), format="nquads")
    g = rdflib.Graph()
    for s, p, o, ctx in ds.quads((None, None, None, None)):
        is_shape = str(ctx).startswith(SHAPES_PREFIX)
        if is_shape != shapes:
            continue
        if predicate_filter is None or str(p) in predicate_filter or str(s).startswith(V2E):
            g.add((s, p, o))
    return g


def shapes_graph() -> rdflib.Graph:
    g = rdflib.Graph()
    for name in ("shapes/ontology.shacl.ttl", "shapes/synonyms.shacl.ttl"):
        g.parse(
            data=resources.files("ontology_studio").joinpath(name).read_text(),
            format="turtle",
        )
    return g


def shacl_gate(
    store: ox.Store, report: GateReport, extra_shapes: rdflib.Graph | None = None
) -> None:
    data = union_graph(store)
    shapes = shapes_graph() + union_graph(store, shapes=True)
    if extra_shapes is not None:
        shapes += extra_shapes
    conforms, results, _ = pyshacl.validate(
        data, shacl_graph=shapes, advanced=True, inference=None, allow_warnings=True
    )
    if not isinstance(results, rdflib.Graph):
        if not conforms:
            report.add("shacl", f"validation could not run: {results}")
        return
    sh = rdflib.Namespace("http://www.w3.org/ns/shacl#")
    for res in results.subjects(rdflib.RDF.type, sh.ValidationResult):
        focus = results.value(res, sh.focusNode)
        msg = results.value(res, sh.resultMessage)
        severity = results.value(res, sh.resultSeverity)
        if severity in (sh.Warning, sh.Info):
            report.warn("shacl", f"{focus}: {msg}")
        else:
            report.add("shacl", f"{focus}: {msg}")


OWL_PREDICATES = {
    RDF + "type",
    "http://www.w3.org/2000/01/rdf-schema#subClassOf",
    OWL + "disjointWith",
    OWL + "equivalentClass",
    OWL + "sameAs",
    OWL + "differentFrom",
    "http://www.w3.org/2000/01/rdf-schema#domain",
    "http://www.w3.org/2000/01/rdf-schema#range",
}


def reasoner_gate(store: ox.Store, report: GateReport) -> None:
    g = rdflib.Graph()
    for s, p, o in union_graph(store, predicate_filter=OWL_PREDICATES):
        if str(s).startswith(V2E) or str(o).startswith(V2E) or str(p) != RDF + "type":
            if str(s).startswith(IMDRF) and str(p) == RDF + "type":
                continue  # SKOS terminology is outside the OWL-modelled part
            g.add((s, p, o))
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    for _, _, msg in g.triples((None, AGENT_ERROR, None)):
        report.add("reasoner", str(msg))
    nothing = rdflib.URIRef(OWL + "Nothing")
    for s in g.subjects(rdflib.RDF.type, nothing):
        if s != nothing:
            report.add("reasoner", f"{s} is inferred to be a member of owl:Nothing")


def concept_notations(store: ox.Store) -> dict[str, str]:
    q = f"SELECT ?c ?n WHERE {{ ?c a <{SKOS}Concept> . OPTIONAL {{ ?c <{SKOS}notation> ?n }} }}"
    out = {}
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        out[sol["c"].value] = sol["n"].value if sol["n"] is not None else ""
    return out


def id_gate(base: ox.Store, candidate: ox.Store, report: GateReport) -> None:
    old, new = concept_notations(base), concept_notations(candidate)
    for iri in sorted(set(old) - set(new)):
        report.add("ids", f"{iri} was removed; released concepts are deprecated, never deleted")
    for iri in sorted(set(old) & set(new)):
        if old[iri] != new[iri]:
            report.add("ids", f"{iri} changed its notation from {old[iri]!r} to {new[iri]!r}")


def deprecated_without_replacement(store: ox.Store) -> set[str]:
    q = f"""SELECT ?c WHERE {{ ?c <{OWL}deprecated> true .
            FILTER NOT EXISTS {{ ?c <http://purl.org/dc/terms/isReplacedBy> ?r }} }}"""
    return {sol["c"].value for sol in store.query(q, use_default_graph_as_union=True)}  # type: ignore[union-attr]


def reference_gate(
    candidate: ox.Store, referenced: dict[str, list[str]], report: GateReport
) -> None:
    """``referenced`` maps concept IRIs to the places that use them."""
    present = set(concept_notations(candidate))
    orphaned = deprecated_without_replacement(candidate)
    for iri, users in sorted(referenced.items()):
        if iri not in present:
            report.add("references", f"{iri} is used by {', '.join(users)} but no longer exists")
        elif iri in orphaned:
            report.add(
                "references",
                f"{iri} is used by {', '.join(users)} and was deprecated without a replacement",
            )


def run_gates(
    candidate: ox.Store,
    base: ox.Store | None = None,
    referenced: dict[str, list[str]] | None = None,
) -> GateReport:
    report = GateReport(passed=True)
    shacl_gate(candidate, report)
    reasoner_gate(candidate, report)
    if base is not None:
        id_gate(base, candidate, report)
    reference_gate(candidate, referenced or {}, report)
    return report
