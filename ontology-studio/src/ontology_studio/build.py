"""Deterministic ontology build with PROV-O provenance and a reproducible release hash.

Inputs are pinned: the FDA CDRH terminology subset file from NCI EVS (FDA codes, NCIt
C-codes, IMDRF codes, FDA preferred terms and definitions), the project's own 21 CFR 803
concepts (``own/mdr803.ttl``), the mdrkit rule table, and the SHACL shapes. Every triple
lives in a named graph for its source, and the provenance graph records, for each named
graph, the source it was derived from, the source checksum and the import run. The run
identifier is a hash of the inputs and the build code, never a clock time, so the same
pinned inputs and code always give the same release hash.

IMDRF codes are used as identifiers. Term labels and definitions are read from the local
download at build time and are not committed to the repository.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import pyoxigraph as ox

from mdrkit.rules import RULE_TABLE_VERSION, rule_table

V2E = "urn:v2e:onto:"
IMDRF = "urn:v2e:imdrf:"
FDA = "urn:v2e:fda:"
GRAPH = "urn:v2e:graph:"
NCIT = "http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
PROV = "http://www.w3.org/ns/prov#"
DCT = "http://purl.org/dc/terms/"
XSD = "http://www.w3.org/2001/XMLSchema#"
PROVENANCE_GRAPH = GRAPH + "provenance"

ANNEX_TITLES = {
    "A": "Medical device problem",
    "B": "Cause investigation: type of investigation",
    "C": "Cause investigation: investigation findings",
    "D": "Cause investigation: investigation conclusion",
    "E": "Health effects: clinical signs, symptoms or conditions",
    "F": "Health effects: health impact",
    "G": "Medical device component",
}
SUBSET_SHORT = {
    "Medical Device Problem": "mdp",
    "Medical Device Component": "mdc",
    "Cause Investigation - Type of Investigation": "cit",
    "Cause Investigation - Investigation Findings": "cif",
    "Cause Investigation - Investigation Conclusion": "cic",
    "Health Effects - Clinical Signs and Symptoms or Conditions": "hec",
    "Health Effects - Health Impact": "hei",
}
IMDRF_PAGE = (
    "https://www.imdrf.org/documents/"
    "terminologies-categorized-adverse-event-reporting-aer-terms-terminology-and-codes"
)
TERMINOLOGY_COLUMNS = [
    "NCIt Subset Code",
    "CDRH Subset Name",
    "NCIt Concept Code",
    "NCIt Preferred Term",
    "NCIt Definition",
    "CDRH Preferred Term",
    "CDRH Source Code",
    "CDRH Definition",
    "IMDRF Code",
]


def nn(iri: str) -> ox.NamedNode:
    return ox.NamedNode(iri)


def lit(text: str, lang: str | None = None, datatype: str | None = None) -> ox.Literal:
    if lang:
        return ox.Literal(text, language=lang)
    if datatype:
        return ox.Literal(text, datatype=nn(datatype))
    return ox.Literal(text)


def imdrf_iri(code: str) -> str:
    return IMDRF + code


def scheme_iri(annex: str) -> str:
    return IMDRF + f"scheme/{annex}"


@dataclass(frozen=True)
class TermRow:
    subset: str
    ncit_code: str
    ncit_term: str
    ncit_definition: str
    fda_term: str
    fda_code: str
    fda_definition: str
    imdrf_code: str


def read_terminology(text: str) -> list[TermRow]:
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    header = next(reader)
    if header != TERMINOLOGY_COLUMNS:
        raise ValueError(f"unexpected terminology columns: {header}")
    rows = []
    for r in reader:
        if not r or not r[8].strip():
            continue
        code = r[8].strip().removeprefix("IMDRF:")
        if not re.fullmatch(r"[A-G]\d{2,7}", code):
            raise ValueError(f"unexpected IMDRF code {r[8]!r}")
        rows.append(
            TermRow(
                subset=r[1].strip(),
                ncit_code=r[2].strip(),
                ncit_term=r[3].strip(),
                ncit_definition=r[4].strip(),
                fda_term=r[5].strip(),
                fda_code=r[6].strip(),
                fda_definition=r[7].strip(),
                imdrf_code=code,
            )
        )
    return rows


def parent_code(code: str, known: set[str]) -> str | None:
    """Nearest existing ancestor: the longest proper prefix of the code that is a code."""
    for end in range(len(code) - 1, 2, -1):
        if code[:end] in known:
            return code[:end]
    return None


@dataclass
class BuildInputs:
    terminology_text: str
    terminology_sha256: str
    terminology_url: str
    own_ttl: str
    shapes_ttl: str
    code_digest: str
    labels: bool = True

    @property
    def run_id(self) -> str:
        h = hashlib.sha256()
        for part in (
            self.terminology_sha256,
            self.own_ttl,
            self.shapes_ttl,
            self.code_digest,
            RULE_TABLE_VERSION,
            str(self.labels),
        ):
            h.update(part.encode())
            h.update(b"\0")
        return h.hexdigest()[:16]


@dataclass
class BuildResult:
    store: ox.Store
    release_hash: str
    run_id: str
    counts: dict[str, int] = field(default_factory=dict)


def code_digest() -> str:
    """Digest of the build code and committed inputs, part of the run identity."""
    pkg = resources.files("ontology_studio")
    h = hashlib.sha256()
    for name in ("build.py", "own/mdr803.ttl", "shapes/ontology.shacl.ttl"):
        h.update(name.encode())
        h.update(pkg.joinpath(name).read_bytes())
    return h.hexdigest()[:16]


def default_inputs(terminology: Path, url: str, *, labels: bool = True) -> BuildInputs:
    raw = terminology.read_bytes()
    pkg = resources.files("ontology_studio")
    return BuildInputs(
        terminology_text=raw.decode("utf-8"),
        terminology_sha256=hashlib.sha256(raw).hexdigest(),
        terminology_url=url,
        own_ttl=pkg.joinpath("own/mdr803.ttl").read_text(),
        shapes_ttl=pkg.joinpath("shapes/ontology.shacl.ttl").read_text(),
        code_digest=code_digest(),
        labels=labels,
    )


def _terminology_quads(rows: list[TermRow], g: ox.NamedNode, labels: bool) -> Iterable[ox.Quad]:
    known = {r.imdrf_code for r in rows}
    a = nn(RDF + "type")
    for annex, title in ANNEX_TITLES.items():
        s = nn(scheme_iri(annex))
        yield ox.Quad(s, a, nn(SKOS + "ConceptScheme"), g)
        yield ox.Quad(s, nn(SKOS + "prefLabel"), lit(f"IMDRF Annex {annex}: {title}", "en"), g)
        yield ox.Quad(s, nn(DCT + "source"), nn(IMDRF_PAGE), g)
    for r in rows:
        c = nn(imdrf_iri(r.imdrf_code))
        annex = r.imdrf_code[0]
        yield ox.Quad(c, a, nn(SKOS + "Concept"), g)
        yield ox.Quad(c, nn(SKOS + "inScheme"), nn(scheme_iri(annex)), g)
        yield ox.Quad(c, nn(SKOS + "notation"), lit(r.imdrf_code), g)
        parent = parent_code(r.imdrf_code, known)
        if parent:
            yield ox.Quad(c, nn(SKOS + "broader"), nn(imdrf_iri(parent)), g)
        else:
            yield ox.Quad(c, nn(SKOS + "topConceptOf"), nn(scheme_iri(annex)), g)
        if labels:
            yield ox.Quad(c, nn(SKOS + "prefLabel"), lit(r.fda_term, "en"), g)
            if r.ncit_term and r.ncit_term.lower() != r.fda_term.lower():
                yield ox.Quad(c, nn(SKOS + "altLabel"), lit(r.ncit_term, "en"), g)
            definition = r.fda_definition or r.ncit_definition
            if definition:
                yield ox.Quad(c, nn(SKOS + "definition"), lit(definition, "en"), g)
        yield ox.Quad(c, nn(SKOS + "exactMatch"), nn(NCIT + r.ncit_code), g)
        fda = nn(f"{FDA}{SUBSET_SHORT[r.subset]}/{r.fda_code}")
        yield ox.Quad(c, nn(SKOS + "exactMatch"), fda, g)
        yield ox.Quad(fda, nn(SKOS + "notation"), lit(r.fda_code), g)
        yield ox.Quad(fda, nn(DCT + "isPartOf"), nn(f"{FDA}{SUBSET_SHORT[r.subset]}"), g)


# Which of the project's own concepts each triage rule implements; impact analysis uses
# these links to report the rule-table entries a change touches.
RULE_CONCEPTS = {
    "R1": ["Death"],
    "R2a": ["LifeThreateningInjury"],
    "R2b": ["PermanentImpairment"],
    "R2c": ["InterventionToPreventImpairment"],
    "R3": ["ReportableMalfunction"],
    "R4a": ["RemedialAction", "FiveDayReport"],
    "R4b": ["FiveDayReport"],
    "R5": ["ThirtyDayReport"],
    "R6": ["NotReportableComplaint"],
}


def _rule_quads(g: ox.NamedNode) -> Iterable[ox.Quad]:
    a = nn(RDF + "type")
    for row in rule_table():
        r = nn(V2E + "rule/" + row["rule_id"])
        for concept in RULE_CONCEPTS.get(row["rule_id"], []):
            yield ox.Quad(r, nn(V2E + "implementsConcept"), nn(V2E + concept), g)
        yield ox.Quad(r, a, nn(V2E + "TriageRule"), g)
        yield ox.Quad(r, nn(RDFS + "label"), lit(row["title"], "en"), g)
        yield ox.Quad(r, nn(V2E + "citesParagraph"), lit(row["citation"]), g)
        yield ox.Quad(r, nn(V2E + "outcome"), lit(row["outcome"]), g)
    yield ox.Quad(nn(V2E + "ruleTable"), nn(V2E + "version"), lit(RULE_TABLE_VERSION), g)


def _load_turtle(store: ox.Store, text: str, graph: ox.NamedNode) -> int:
    before = len(store)
    store.load(text.encode(), format=ox.RdfFormat.TURTLE, to_graph=graph)
    return len(store) - before


def build(inputs: BuildInputs) -> BuildResult:
    store = ox.Store()
    run = nn(f"urn:v2e:run:{inputs.run_id}")
    rows = read_terminology(inputs.terminology_text)
    term_graph = nn(GRAPH + f"terminology/{inputs.terminology_sha256[:12]}")
    own_graph = nn(GRAPH + f"own/{hashlib.sha256(inputs.own_ttl.encode()).hexdigest()[:12]}")
    rule_graph = nn(GRAPH + f"rules/{RULE_TABLE_VERSION.split(':')[1]}")
    counts = {"terminology_concepts": len(rows)}
    for q in _terminology_quads(rows, term_graph, inputs.labels):
        store.add(q)
    counts["own_triples"] = _load_turtle(store, inputs.own_ttl, own_graph)
    for q in _rule_quads(rule_graph):
        store.add(q)
    prov = nn(PROVENANCE_GRAPH)
    a = nn(RDF + "type")
    store.add(ox.Quad(run, a, nn(PROV + "Activity"), prov))
    store.add(ox.Quad(run, nn(V2E + "codeDigest"), lit(inputs.code_digest), prov))
    sources = [
        (term_graph, inputs.terminology_url, inputs.terminology_sha256),
        (
            own_graph,
            "ontology-studio/src/ontology_studio/own/mdr803.ttl",
            hashlib.sha256(inputs.own_ttl.encode()).hexdigest(),
        ),
        (rule_graph, "packages/mdrkit/src/mdrkit/rules.py", RULE_TABLE_VERSION),
    ]
    for graph, source, checksum in sources:
        src = nn(source) if source.startswith("http") else nn(f"urn:v2e:file:{source}")
        store.add(ox.Quad(graph, a, nn(PROV + "Entity"), prov))
        store.add(ox.Quad(graph, nn(PROV + "wasDerivedFrom"), src, prov))
        store.add(ox.Quad(graph, nn(PROV + "wasGeneratedBy"), run, prov))
        store.add(ox.Quad(graph, nn(V2E + "sourceChecksum"), lit(checksum), prov))
        store.add(ox.Quad(run, nn(PROV + "used"), src, prov))
    counts["quads"] = len(store)
    return BuildResult(
        store=store, release_hash=release_hash(store), run_id=inputs.run_id, counts=counts
    )


def canonical_nquads(store: ox.Store) -> list[str]:
    """Sorted N-Quads lines; the build emits no blank nodes, so this is canonical."""
    buf = io.BytesIO()
    store.dump(buf, format=ox.RdfFormat.N_QUADS)
    lines = [ln for ln in buf.getvalue().decode("utf-8").splitlines() if ln.strip()]
    if any("_:" in ln.split(" ", 1)[0] for ln in lines):
        raise ValueError("blank nodes would make the release hash unstable")
    return sorted(lines)


def release_hash(store: ox.Store) -> str:
    h = hashlib.sha256()
    for line in canonical_nquads(store):
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return "sha256:" + h.hexdigest()


def lookup_pack(store: ox.Store, version: str) -> dict[str, object]:
    """Compact pack read by mdrkit: code, annex, broader codes, deprecation, label."""
    q = f"""
    PREFIX skos: <{SKOS}>
    PREFIX owl: <{OWL}>
    PREFIX dcterms: <{DCT}>
    SELECT ?code ?broader ?label ?dep ?rep WHERE {{
      ?c skos:notation ?code ; skos:inScheme ?scheme .
      FILTER(STRSTARTS(STR(?c), "{IMDRF}"))
      OPTIONAL {{ ?c skos:broader ?b . ?b skos:notation ?broader }}
      OPTIONAL {{ ?c skos:prefLabel ?label FILTER(LANG(?label) = "en") }}
      OPTIONAL {{ ?c owl:deprecated ?dep }}
      OPTIONAL {{ ?c dcterms:isReplacedBy ?r . ?r skos:notation ?rep }}
    }}"""
    concepts: dict[str, dict[str, object]] = {}
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        code = sol["code"].value
        entry = concepts.setdefault(code, {"annex": code[0], "broader": []})
        if sol["broader"] is not None and sol["broader"].value not in entry["broader"]:  # type: ignore[operator]
            entry["broader"].append(sol["broader"].value)  # type: ignore[union-attr]
        if sol["label"] is not None:
            entry["label"] = sol["label"].value
        if sol["dep"] is not None and sol["dep"].value == "true":
            entry["deprecated"] = True
        if sol["rep"] is not None:
            entry["replaced_by"] = sol["rep"].value
    for entry in concepts.values():
        entry["broader"] = sorted(entry["broader"])  # type: ignore[arg-type]
    return {"version": version, "concepts": dict(sorted(concepts.items()))}


def write_pack(pack: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pack, sort_keys=True, indent=1) + "\n")
