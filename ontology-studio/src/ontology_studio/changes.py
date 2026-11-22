"""Change requests: structured patches compiled to SPARQL Update.

A change request records its author (human or AI), rationale, evidence and a list of
operations. Operations never delete a concept: removal is expressed as deprecation with
a replacement. Inserted triples go to a named graph for the change request, whose
provenance (author, rationale, evidence) is recorded in the provenance graph, so every
triple still carries its PROV-O provenance after an edit.
"""

from __future__ import annotations

import hashlib
import io
import json
from typing import Annotated, Literal

import pyoxigraph as ox
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ontology_studio.build import DCT, GRAPH, IMDRF, OWL, PROV, PROVENANCE_GRAPH, SKOS, V2E

OIO = "http://www.geneontology.org/formats/oboInOwl#"

# OBO-style synonym scopes (OBO Academy, "Synonym Properties"). The scoped property is
# asserted beside skos:altLabel, which stays the union every index and display reads.
SYNONYM_SCOPES = {
    "exact": OIO + "hasExactSynonym",
    "narrow": OIO + "hasNarrowSynonym",
    "broad": OIO + "hasBroadSynonym",
    "related": OIO + "hasRelatedSynonym",
}


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    locator: str = ""
    quote: str = ""


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AddConcept(_Op):
    op: Literal["add_concept"] = "add_concept"
    code: str = Field(pattern=r"^[A-G]\d{2,8}$")
    pref_label: str
    definition: str
    broader: list[str] = Field(default_factory=list)
    alt_labels: list[str] = Field(default_factory=list)


class SetLabel(_Op):
    op: Literal["set_label"] = "set_label"
    code: str
    label: str
    kind: Literal["pref", "alt"] = "pref"
    lang: str = "en"
    scope: Literal["exact", "narrow", "broad", "related"] | None = None

    @model_validator(mode="after")
    def _scope_only_on_synonyms(self) -> SetLabel:
        if self.scope is not None and self.kind != "alt":
            raise ValueError("a synonym scope applies to kind 'alt' only")
        return self


class RemoveAltLabel(_Op):
    op: Literal["remove_alt_label"] = "remove_alt_label"
    code: str
    label: str
    lang: str = "en"


class SetDefinition(_Op):
    op: Literal["set_definition"] = "set_definition"
    code: str
    definition: str
    lang: str = "en"


class Deprecate(_Op):
    op: Literal["deprecate"] = "deprecate"
    code: str
    replaced_by: str | None = None


class Move(_Op):
    op: Literal["move"] = "move"
    code: str
    broader: list[str]


class AddMapping(_Op):
    op: Literal["add_mapping"] = "add_mapping"
    code: str
    target: str
    relation: Literal[
        "exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch", "related"
    ] = "closeMatch"


class DeleteConcept(_Op):
    """Accepted as input so the gates can reject it; concepts are never deleted."""

    op: Literal["delete_concept"] = "delete_concept"
    code: str


class AddShape(_Op):
    op: Literal["add_shape"] = "add_shape"
    turtle: str


Operation = Annotated[
    AddConcept
    | SetLabel
    | RemoveAltLabel
    | SetDefinition
    | Deprecate
    | Move
    | AddMapping
    | DeleteConcept
    | AddShape,
    Field(discriminator="op"),
]


class ChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cr_id: str = Field(pattern=r"^cr-[a-z0-9-]+$")
    base_release: str
    author_id: str
    author_type: Literal["human", "ai"]
    model_snapshot_id: str | None = None
    prompt_sha256: str | None = None
    rationale: str = Field(min_length=10)
    evidence: list[Evidence] = Field(default_factory=list)
    operations: list[Operation] = Field(min_length=1)

    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()

    def touched_codes(self) -> set[str]:
        codes = set()
        for op in self.operations:
            code = getattr(op, "code", None)
            if code:
                codes.add(code)
            for attr in ("broader",):
                codes.update(getattr(op, attr, []) or [])
            rep = getattr(op, "replaced_by", None)
            if rep:
                codes.add(rep)
        return codes


def iri_for(ref: str) -> str:
    """A code like A0101 becomes its concept IRI; full IRIs pass through."""
    if ref.startswith(("urn:", "http://", "https://")):
        return ref
    return IMDRF + ref


def _str(text: str, lang: str | None = None) -> str:
    esc = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{esc}"@{lang}' if lang else f'"{esc}"'


def edit_graph(cr: ChangeRequest) -> str:
    return GRAPH + f"edits/{cr.cr_id}"


def compile_update(cr: ChangeRequest) -> str:
    """SPARQL 1.1 Update text for the change request."""
    g = f"<{edit_graph(cr)}>"
    parts: list[str] = []

    def insert(triples: list[str]) -> None:
        parts.append("INSERT DATA { GRAPH " + g + " { " + " ".join(triples) + " } }")

    def delete_any(s: str, p: str, filt: str = "") -> None:
        parts.append(
            f"DELETE {{ GRAPH ?g {{ <{s}> <{p}> ?o }} }} WHERE {{ GRAPH ?g {{ <{s}> "
            f"<{p}> ?o {filt} }} }}"
        )

    for op in cr.operations:
        if isinstance(op, AddConcept):
            c = iri_for(op.code)
            scheme = IMDRF + f"scheme/{op.code[0]}"
            triples = [
                f"<{c}> a <{SKOS}Concept> .",
                f"<{c}> <{SKOS}inScheme> <{scheme}> .",
                f"<{c}> <{SKOS}notation> {_str(op.code)} .",
                f"<{c}> <{SKOS}prefLabel> {_str(op.pref_label, 'en')} .",
                f"<{c}> <{SKOS}definition> {_str(op.definition, 'en')} .",
            ]
            triples += [f"<{c}> <{SKOS}broader> <{iri_for(b)}> ." for b in op.broader]
            triples += [f"<{c}> <{SKOS}altLabel> {_str(a, 'en')} ." for a in op.alt_labels]
            if not op.broader:
                triples.append(f"<{c}> <{SKOS}topConceptOf> <{scheme}> .")
            insert(triples)
        elif isinstance(op, SetLabel):
            c = iri_for(op.code)
            if op.kind == "pref":
                delete_any(c, SKOS + "prefLabel", f'FILTER(LANG(?o) = "{op.lang}")')
                insert([f"<{c}> <{SKOS}prefLabel> {_str(op.label, op.lang)} ."])
            else:
                triples = [f"<{c}> <{SKOS}altLabel> {_str(op.label, op.lang)} ."]
                if op.scope:
                    triples.append(
                        f"<{c}> <{SYNONYM_SCOPES[op.scope]}> {_str(op.label, op.lang)} ."
                    )
                insert(triples)
        elif isinstance(op, RemoveAltLabel):
            c = iri_for(op.code)
            for pred in (SKOS + "altLabel", *SYNONYM_SCOPES.values()):
                parts.append(
                    f"DELETE WHERE {{ GRAPH ?g {{ <{c}> <{pred}> {_str(op.label, op.lang)} }} }}"
                )
        elif isinstance(op, SetDefinition):
            c = iri_for(op.code)
            delete_any(c, SKOS + "definition", f'FILTER(LANG(?o) = "{op.lang}")')
            insert([f"<{c}> <{SKOS}definition> {_str(op.definition, op.lang)} ."])
        elif isinstance(op, Deprecate):
            c = iri_for(op.code)
            triples = [
                f'<{c}> <{OWL}deprecated> "true"^^<http://www.w3.org/2001/XMLSchema#boolean> .'
            ]
            if op.replaced_by:
                triples.append(f"<{c}> <{DCT}isReplacedBy> <{iri_for(op.replaced_by)}> .")
            insert(triples)
        elif isinstance(op, Move):
            c = iri_for(op.code)
            delete_any(c, SKOS + "broader")
            delete_any(c, SKOS + "topConceptOf")
            if op.broader:
                insert([f"<{c}> <{SKOS}broader> <{iri_for(b)}> ." for b in op.broader])
            else:
                insert([f"<{c}> <{SKOS}topConceptOf> <{IMDRF}scheme/{op.code[0]}> ."])
        elif isinstance(op, AddMapping):
            c = iri_for(op.code)
            insert([f"<{c}> <{SKOS}{op.relation}> <{iri_for(op.target)}> ."])
        elif isinstance(op, DeleteConcept):
            c = iri_for(op.code)
            parts.append(
                f"DELETE {{ GRAPH ?g {{ <{c}> ?p ?o }} }} WHERE {{ GRAPH ?g {{ <{c}> ?p ?o }} }}"
            )
            parts.append(
                f"DELETE {{ GRAPH ?g {{ ?s ?p <{c}> }} }} WHERE {{ GRAPH ?g {{ ?s ?p <{c}> }} }}"
            )
        elif isinstance(op, AddShape):
            pass  # shapes are loaded as Turtle by apply(), not through SPARQL text
    prov = f"<{PROVENANCE_GRAPH}>"
    cr_iri = f"<urn:v2e:cr:{cr.cr_id}>"
    actor = f"<urn:v2e:actor:{cr.author_id}>"
    meta = [
        f"{g} a <{PROV}Entity> .",
        f"{g} <{PROV}wasDerivedFrom> {cr_iri} .",
        f"{cr_iri} <{PROV}wasAttributedTo> {actor} .",
        f"{cr_iri} <{V2E}rationale> {_str(cr.rationale)} .",
        f"{cr_iri} <{V2E}authorType> {_str(cr.author_type)} .",
        f"{cr_iri} <{V2E}requestDigest> {_str(cr.digest())} .",
    ]
    if cr.model_snapshot_id:
        meta.append(f"{cr_iri} <{V2E}modelSnapshot> {_str(cr.model_snapshot_id)} .")
    parts.append("INSERT DATA { GRAPH " + prov + " { " + " ".join(meta) + " } }")
    return " ;\n".join(parts)


def copy_store(store: ox.Store) -> ox.Store:
    buf = io.BytesIO()
    store.dump(buf, format=ox.RdfFormat.N_QUADS)
    out = ox.Store()
    out.load(buf.getvalue(), format=ox.RdfFormat.N_QUADS)
    return out


SHAPES_GRAPH_PREFIX = GRAPH + "shapes/"


def skolemized_shape_quads(turtle: str, cr_id: str, index: int) -> list[ox.Quad]:
    """Parse a shape and replace blank nodes with stable IRIs (RDFC-1.0 canonical labels),
    so that releases keep a canonical, hashable form."""
    ds = ox.Dataset()
    for q in ox.parse(turtle.encode(), format=ox.RdfFormat.TURTLE):
        ds.add(ox.Quad(q.subject, q.predicate, q.object, ox.DefaultGraph()))
    ds.canonicalize(ox.CanonicalizationAlgorithm.RDFC_1_0)
    graph = ox.NamedNode(f"{SHAPES_GRAPH_PREFIX}{cr_id}/{index}")

    def fix(term: ox.NamedNode | ox.BlankNode | ox.Literal) -> ox.NamedNode | ox.Literal:
        if isinstance(term, ox.BlankNode):
            return ox.NamedNode(f"urn:v2e:shape-node:{cr_id}:{index}:{term.value}")
        return term  # type: ignore[return-value]

    return [
        ox.Quad(fix(q.subject), q.predicate, fix(q.object), graph)  # type: ignore[arg-type]
        for q in ds
    ]


def apply_change(store: ox.Store, cr: ChangeRequest) -> ox.Store:
    """Return a candidate store with the change applied; the input store is unchanged."""
    cand = copy_store(store)
    cand.update(compile_update(cr))
    for i, op in enumerate(cr.operations):
        if isinstance(op, AddShape):
            for q in skolemized_shape_quads(op.turtle, cr.cr_id, i):
                cand.add(q)
    return cand


def load_request(text: str) -> ChangeRequest:
    return ChangeRequest.model_validate(json.loads(text))
