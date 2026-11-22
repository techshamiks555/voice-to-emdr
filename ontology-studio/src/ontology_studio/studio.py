"""The studio: pinned inputs, the release chain, validation and publishing.

A release is rebuilt as the deterministic source build plus the change requests of every
release in its chain, applied in order. Change requests are committed under ``changes/``
so any release can be reproduced and its hash checked against ``releases/index.json``.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyoxigraph as ox

from ontology_studio.build import IMDRF, BuildResult, build, default_inputs, release_hash
from ontology_studio.changes import ChangeRequest, apply_change, load_request
from ontology_studio.gates import GateReport, run_gates
from ontology_studio.impact import ImpactReport, analyse, load_contracts, rule_links
from ontology_studio.release import Diff, ReleaseStore, bump, diff, is_breaking, release_notes

FIRST_VERSION = "0.1.0"


class TerminologyMissing(RuntimeError):
    pass


@dataclass
class Validation:
    cr: ChangeRequest
    gates: GateReport
    impact: ImpactReport
    diff: Diff
    base_version: str
    next_version: str
    breaking: bool
    candidate: ox.Store

    @property
    def passed(self) -> bool:
        return self.gates.passed and not self.diff.empty

    def summary(self) -> dict[str, Any]:
        return {
            "cr_id": self.cr.cr_id,
            "passed": self.passed,
            "gate_failures": self.gates.failures,
            "gate_warnings": self.gates.warnings,
            "impact": self.impact.as_dict(),
            "diff": self.diff.as_dict(),
            "base_version": self.base_version,
            "next_version": self.next_version,
            "breaking": self.breaking,
            "required_approvals": 2 if self.breaking else 1,
        }


class Studio:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.sources = json.loads((self.root / "sources.json").read_text())
        self.releases = ReleaseStore(self.root / "releases", self.root / ".runtime")
        self.changes_dir = self.root / "changes"
        self.contracts_dir = self.root / "contracts"
        self._cache: dict[str, ox.Store] = {}

    @classmethod
    def locate(cls, root: str | Path | None = None) -> Studio:
        if root is not None:
            return cls(Path(root))
        here = Path.cwd()
        for cand in (here, here / "ontology-studio"):
            if (cand / "sources.json").exists() and (cand / "contracts").exists():
                return cls(cand)
        raise FileNotFoundError("run from the ontology-studio folder or pass --root")

    @property
    def terminology_path(self) -> Path:
        name = self.sources["terminology"]["filename"]
        for cand in (self.root / "data" / "raw" / name, self.root.parent / "data" / "raw" / name):
            if cand.exists():
                return cand
        raise TerminologyMissing(f"{name} not found; run `onto fetch` first")

    def fetch(self) -> Path:
        meta = self.sources["terminology"]
        target = self.root / "data" / "raw" / meta["filename"]
        try:
            existing = self.terminology_path
        except TerminologyMissing:
            existing = None
        if existing is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(meta["url"], headers={"User-Agent": "voice-to-emdr/0.1"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                target.write_bytes(resp.read())
            existing = target
        digest = hashlib.sha256(existing.read_bytes()).hexdigest()
        if digest != meta["sha256"]:
            raise RuntimeError(f"terminology checksum {digest[:12]} does not match the pin")
        return existing

    def source_build(self) -> BuildResult:
        path = self.fetch()
        return build(default_inputs(path, self.sources["terminology"]["url"]))

    def load_cr(self, cr_id: str) -> ChangeRequest:
        return load_request((self.changes_dir / f"{cr_id}.json").read_text())

    def chain(self, version: str) -> list[str]:
        idx = self.releases.index()
        crs: list[str] = []
        v: str | None = version
        while v is not None:
            entry = idx["releases"][v]
            crs = list(entry["change_requests"]) + crs
            v = entry["parent"]
        return crs

    def store_for(self, version: str) -> ox.Store:
        if version not in self._cache:
            store = self.source_build().store
            for cr_id in self.chain(version):
                store = apply_change(store, self.load_cr(cr_id))
            self._cache[version] = store
        return self._cache[version]

    @property
    def current(self) -> str | None:
        cur = self.releases.index()["current"]
        return str(cur) if cur is not None else None

    def init(self) -> str:
        """Publish the first release from the pinned sources, once."""
        if self.current is not None:
            return self.current
        result = self.source_build()
        report = run_gates(result.store)
        if not report.passed:
            raise RuntimeError(f"source build fails the gates: {report.failures}")
        notes = release_notes(FIRST_VERSION, None, diff(ox.Store(), result.store), [])
        self.releases.publish(
            result.store,
            FIRST_VERSION,
            result.release_hash,
            parent=None,
            change_requests=[],
            notes=notes,
            inputs=self.input_pins(),
        )
        return FIRST_VERSION

    def input_pins(self) -> dict[str, str]:
        res = default_inputs(self.terminology_path, self.sources["terminology"]["url"])
        return {
            "terminology_sha256": res.terminology_sha256,
            "code_digest": res.code_digest,
            "run_id": res.run_id,
        }

    def check(self, version: str | None = None) -> tuple[bool, str, str]:
        """Rebuild a release from pinned sources and its chain; compare hashes."""
        version = version or self.current
        if version is None:
            raise RuntimeError("no release yet; run `onto build`")
        self._cache.pop(version, None)
        rebuilt = release_hash(self.store_for(version))
        expected = self.releases.index()["releases"][version]["release_hash"]
        return rebuilt == expected, rebuilt, expected

    def referenced(self, base: ox.Store) -> dict[str, list[str]]:
        refs: dict[str, list[str]] = {}
        for iri, rules in rule_links(base).items():
            refs.setdefault(iri, []).extend(f"rule {r}" for r in rules)
        for e in load_contracts(self.contracts_dir):
            refs.setdefault(IMDRF + e.code, []).append(f"contract {e.contract}")
        return refs

    def validate(
        self, cr: ChangeRequest, *, record_codes: dict[str, list[str]] | None = None
    ) -> Validation:
        base_version = self.current
        if base_version is None:
            raise RuntimeError("no release yet; run `onto build`")
        base = self.store_for(base_version)
        candidate = apply_change(base, cr)
        gates = run_gates(candidate, base, self.referenced(base))
        index_docs = self.root / ".runtime" / "index" / base_version / "docs.jsonl"
        impact = analyse(
            cr,
            base,
            load_contracts(self.contracts_dir),
            index_docs=index_docs,
            record_codes=record_codes,
        )
        d = diff(base, candidate)
        return Validation(
            cr=cr,
            gates=gates,
            impact=impact,
            diff=d,
            base_version=base_version,
            next_version=bump(base_version, d),
            breaking=is_breaking(d),
            candidate=candidate,
        )

    def publish(self, v: Validation) -> str:
        """Write the new release. Callers must have checked the signatures first."""
        if not v.passed:
            raise RuntimeError("change request does not pass the gates")
        if self.current != v.base_version:
            raise RuntimeError("the current release moved since validation; validate again")
        self.changes_dir.mkdir(parents=True, exist_ok=True)
        (self.changes_dir / f"{v.cr.cr_id}.json").write_text(v.cr.model_dump_json(indent=2) + "\n")
        notes = release_notes(v.next_version, v.base_version, v.diff, [v.cr.cr_id])
        self.releases.publish(
            v.candidate,
            v.next_version,
            release_hash(v.candidate),
            parent=v.base_version,
            change_requests=[v.cr.cr_id],
            notes=notes,
            inputs=self.input_pins(),
        )
        self._cache[v.next_version] = v.candidate
        return v.next_version
