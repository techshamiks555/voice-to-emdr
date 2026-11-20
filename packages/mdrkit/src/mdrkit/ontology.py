"""Read-only loader for pinned ontology releases built by ontology-studio.

mdrkit never builds or edits the ontology. It reads a release's compact lookup pack (a
JSON file) and checks it against a pin: the release version and the SHA-256 of the pack.
A pack whose hash differs from its pin is refused.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class OntologyPinError(RuntimeError):
    pass


@dataclass(frozen=True)
class Concept:
    code: str
    annex: str
    broader: tuple[str, ...]
    deprecated: bool
    replaced_by: str | None
    label: str | None


@dataclass(frozen=True)
class OntologyRelease:
    version: str
    pack_sha256: str
    concepts: dict[str, Concept]

    def exists(self, code: str) -> bool:
        return code in self.concepts

    def is_valid(self, code: str) -> bool:
        """A code that exists and is not deprecated."""
        c = self.concepts.get(code)
        return c is not None and not c.deprecated

    def resolve(self, code: str) -> str | None:
        """Follow deprecation replacements to a current code."""
        seen = set()
        while code in self.concepts and self.concepts[code].deprecated:
            if code in seen:
                return None
            seen.add(code)
            nxt = self.concepts[code].replaced_by
            if nxt is None:
                return None
            code = nxt
        return code if code in self.concepts else None

    def ancestors(self, code: str) -> list[str]:
        out: list[str] = []
        stack = list(self.concepts[code].broader) if code in self.concepts else []
        while stack:
            c = stack.pop()
            if c not in out:
                out.append(c)
                if c in self.concepts:
                    stack.extend(self.concepts[c].broader)
        return out


def pack_hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_release(pack: Path, pin: dict[str, Any]) -> OntologyRelease:
    """Load a lookup pack after checking it against ``{"version", "pack_sha256"}``."""
    actual = pack_hash(pack)
    if actual != pin["pack_sha256"]:
        raise OntologyPinError(f"pack hash {actual} does not match pin {pin['pack_sha256']}")
    data = json.loads(Path(pack).read_text())
    if data["version"] != pin["version"]:
        raise OntologyPinError(
            f"pack version {data['version']} does not match pin {pin['version']}"
        )
    concepts = {
        code: Concept(
            code=code,
            annex=c["annex"],
            broader=tuple(c.get("broader", [])),
            deprecated=bool(c.get("deprecated", False)),
            replaced_by=c.get("replaced_by"),
            label=c.get("label"),
        )
        for code, c in data["concepts"].items()
    }
    return OntologyRelease(version=data["version"], pack_sha256=actual, concepts=concepts)
