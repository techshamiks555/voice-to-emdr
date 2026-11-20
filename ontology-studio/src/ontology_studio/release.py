"""Releases: concept-level diffs, semantic versions, notes, artifacts and rollback.

A release is the deterministic build from pinned sources plus the approved change
requests applied in order, so any release can be rebuilt and its hash checked. The
committed index (``releases/index.json``) records each release's hash, its parent, the
change requests it contains and the hash of its ID-only lookup pack. Artifacts that carry
term labels (Turtle, TriG, JSON-LD and the labelled pack) are written under ``.runtime``
and stored write-once by SHA-256 through recordkit's artifact store; they are not
committed. Versions: major for a deprecation, a move or a changed definition; minor for
additions (concepts, labels, mappings, shapes); patch for a changed preferred label.
"""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyoxigraph as ox

from ontology_studio.build import DCT, IMDRF, OWL, SKOS, lookup_pack
from recordkit.artifacts import ArtifactStore


def concept_index(store: ox.Store) -> dict[str, dict[str, Any]]:
    q = f"""SELECT ?c ?p ?o WHERE {{ ?c a <{SKOS}Concept> . ?c ?p ?o .
              FILTER(?p IN (<{SKOS}prefLabel>, <{SKOS}altLabel>, <{SKOS}definition>,
                <{SKOS}broader>, <{SKOS}notation>, <{OWL}deprecated>, <{DCT}isReplacedBy>,
                <{SKOS}exactMatch>, <{SKOS}closeMatch>, <{SKOS}broadMatch>,
                <{SKOS}narrowMatch>, <{SKOS}relatedMatch>, <{SKOS}related>)) }}"""
    out: dict[str, dict[str, Any]] = {}
    for sol in store.query(q, use_default_graph_as_union=True):  # type: ignore[union-attr]
        c = sol["c"].value
        p = sol["p"].value.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        o = sol["o"]
        val = (
            o.value
            if not isinstance(o, ox.Literal) or not o.language
            else f"{o.value}@{o.language}"
        )
        out.setdefault(c, {}).setdefault(p, set()).add(val)
    return out


MAPPING_KEYS = ("exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch", "related")


@dataclass
class Diff:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    deprecated: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)
    relabelled: list[str] = field(default_factory=list)
    alt_labels_changed: list[str] = field(default_factory=list)
    redefined: list[str] = field(default_factory=list)
    mappings_changed: list[str] = field(default_factory=list)
    shapes_changed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}

    @property
    def empty(self) -> bool:
        return not any(v for v in self.__dict__.values())


def diff(old: ox.Store, new: ox.Store) -> Diff:
    a, b = concept_index(old), concept_index(new)
    d = Diff()
    d.added = sorted(set(b) - set(a))
    d.removed = sorted(set(a) - set(b))
    for c in sorted(set(a) & set(b)):
        x, y = a[c], b[c]
        if y.get("deprecated") and not x.get("deprecated"):
            d.deprecated.append(c)
        if x.get("broader", set()) != y.get("broader", set()):
            d.moved.append(c)
        if x.get("prefLabel", set()) != y.get("prefLabel", set()):
            d.relabelled.append(c)
        if x.get("altLabel", set()) != y.get("altLabel", set()):
            d.alt_labels_changed.append(c)
        if x.get("definition", set()) != y.get("definition", set()):
            d.redefined.append(c)
        if any(x.get(k, set()) != y.get(k, set()) for k in MAPPING_KEYS):
            d.mappings_changed.append(c)
    d.shapes_changed = _shape_quads(old) != _shape_quads(new)
    return d


def _shape_quads(store: ox.Store) -> set[str]:
    return {str(q) for q in store if str(q.graph_name.value).startswith("urn:v2e:graph:shapes/")}  # type: ignore[union-attr]


def bump(version: str, d: Diff) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    if d.removed or d.deprecated or d.moved or d.redefined:
        return f"{major + 1}.0.0"
    if d.added or d.alt_labels_changed or d.mappings_changed or d.shapes_changed:
        return f"{major}.{minor + 1}.0"
    if d.relabelled:
        return f"{major}.{minor}.{patch + 1}"
    return version


def is_breaking(d: Diff) -> bool:
    return bool(d.removed or d.deprecated or d.moved or d.redefined)


def _code(iri: str) -> str:
    return iri.removeprefix(IMDRF)


def release_notes(version: str, parent: str | None, d: Diff, crs: list[str]) -> str:
    """Notes from the diff. Codes only: term labels are not redistributed."""
    lines = [f"# Ontology release {version}", ""]
    lines.append(f"Parent release: {parent or 'none (built from pinned sources)'}.")
    lines.append(f"Change requests: {', '.join(crs) if crs else 'none'}.")
    lines.append("")
    sections = [
        ("Added concepts", d.added),
        ("Deprecated concepts", d.deprecated),
        ("Moved in the hierarchy", d.moved),
        ("Preferred label changed", d.relabelled),
        ("Synonyms changed", d.alt_labels_changed),
        ("Definition changed", d.redefined),
        ("Mappings changed", d.mappings_changed),
        ("Removed (never expected)", d.removed),
    ]
    for title, items in sections:
        if items:
            lines.append(f"## {title}")
            lines.append("")
            lines.extend(f"- {_code(i)}" for i in items)
            lines.append("")
    if d.shapes_changed:
        lines += ["## SHACL shapes changed", ""]
    return "\n".join(lines).rstrip() + "\n"


def ids_pack(store: ox.Store, version: str) -> dict[str, Any]:
    pack = lookup_pack(store, version)
    concepts = pack["concepts"]
    assert isinstance(concepts, dict)
    for entry in concepts.values():
        entry.pop("label", None)
    return pack


def pack_bytes(pack: dict[str, Any]) -> bytes:
    return (json.dumps(pack, sort_keys=True, indent=1) + "\n").encode()


@dataclass
class ReleaseStore:
    """Committed index and notes under ``root``; labelled artifacts under ``runtime``."""

    root: Path
    runtime: Path

    @property
    def index_path(self) -> Path:
        return self.root / "index.json"

    def index(self) -> dict[str, Any]:
        if not self.index_path.exists():
            return {"current": None, "releases": {}, "history": []}
        data: dict[str, Any] = json.loads(self.index_path.read_text())
        return data

    def save_index(self, idx: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(idx, indent=2, sort_keys=True) + "\n")

    def publish(
        self,
        store: ox.Store,
        version: str,
        release_hash: str,
        *,
        parent: str | None,
        change_requests: list[str],
        notes: str,
        inputs: dict[str, str],
    ) -> dict[str, Any]:
        idx = self.index()
        if version in idx["releases"]:
            raise ValueError(f"release {version} already exists; releases are immutable")
        ids = ids_pack(store, version)
        ids_raw = pack_bytes(ids)
        out = self.root / version
        out.mkdir(parents=True, exist_ok=True)
        (out / "pack-ids.json").write_bytes(ids_raw)
        (out / "NOTES.md").write_text(notes)
        art = self.write_artifacts(store, version)
        entry = {
            "release_hash": release_hash,
            "parent": parent,
            "change_requests": change_requests,
            "ids_pack_sha256": "sha256:" + hashlib.sha256(ids_raw).hexdigest(),
            "inputs": inputs,
            "artifacts_sha256": art,
        }
        idx["releases"][version] = entry
        idx["current"] = version
        idx["history"].append({"event": "publish", "version": version})
        self.save_index(idx)
        return entry

    def write_artifacts(self, store: ox.Store, version: str) -> dict[str, str]:
        """Labelled serialisations, stored write-once by hash (not committed)."""
        target = self.runtime / "releases" / version
        target.mkdir(parents=True, exist_ok=True)
        blobs: dict[str, bytes] = {}
        for name, fmt in (
            ("ontology.ttl", ox.RdfFormat.TURTLE),
            ("ontology.trig", ox.RdfFormat.TRIG),
            ("ontology.nq", ox.RdfFormat.N_QUADS),
        ):
            buf = io.BytesIO()
            if fmt == ox.RdfFormat.TURTLE:
                # Turtle has no named graphs: serialise the merge of all graphs.
                merged = ox.Store()
                for q in store:
                    merged.add(ox.Quad(q.subject, q.predicate, q.object, ox.DefaultGraph()))
                merged.dump(buf, format=fmt, from_graph=ox.DefaultGraph())
            else:
                store.dump(buf, format=fmt)
            blobs[name] = buf.getvalue()
        blobs["ontology.jsonld"] = _jsonld(store)
        blobs["pack-labels.json"] = pack_bytes(lookup_pack(store, version))
        artifacts = ArtifactStore(self.runtime / "artifacts")
        shas = {}
        for name, data in blobs.items():
            (target / name).write_bytes(data)
            shas[name] = artifacts.put(data)
        return shas

    def rollback(self, version: str) -> None:
        idx = self.index()
        if version not in idx["releases"]:
            raise KeyError(f"no release {version}")
        previous = idx["current"]
        idx["current"] = version
        idx["history"].append({"event": "rollback", "from": previous, "to": version})
        self.save_index(idx)


def _jsonld(store: ox.Store) -> bytes:
    """Flat JSON-LD (expanded form) of the merged default graph."""
    nodes: dict[str, dict[str, list[dict[str, str]]]] = {}
    for q in sorted(store, key=str):
        s = q.subject.value
        node = nodes.setdefault(s, {"@id": s})  # type: ignore[dict-item]
        o = q.object
        if isinstance(o, ox.Literal):
            val: dict[str, str] = {"@value": o.value}
            if o.language:
                val["@language"] = o.language
            elif o.datatype.value != "http://www.w3.org/2001/XMLSchema#string":
                val["@type"] = o.datatype.value
        else:
            val = {"@id": o.value}
        node.setdefault(q.predicate.value, []).append(val)  # type: ignore[union-attr, arg-type]
    return (json.dumps(list(nodes.values()), sort_keys=True, indent=1) + "\n").encode()
