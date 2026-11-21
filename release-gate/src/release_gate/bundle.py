"""Content-hashed release bundles with lineage.

A bundle names everything a release depends on, each by SHA-256: the module's eval
manifest, its ledger and raw results, its compacted model caches, the workspace lockfile
and the dataset pins, plus the git commit and the gate decision that admitted it. The
bundle hash is the SHA-256 of the canonical JSON, so two bundles with the same hash
describe the same release.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from loopkit.cache import canonical_json

LINEAGE_FILES = ("uv.lock", "packages/mdrkit/datacards/pins.json")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _commit(repo: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout.strip()


def make(repo: Path, module: str, gate_decision: dict[str, Any] | None = None) -> dict[str, Any]:
    root = repo / module
    meta = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    paths = [root / "evals.yaml", root / "ledger" / "ledger.jsonl"]
    paths += sorted((root / "ledger" / "raw").glob("*.json*"))
    paths += sorted((root / "cache").glob("**/*.jsonl.gz"))
    artifacts = [
        {"path": str(p.relative_to(repo)), "sha256": sha256_file(p), "bytes": p.stat().st_size}
        for p in paths
        if p.is_file()
    ]
    lineage = [
        {"path": rel, "sha256": sha256_file(repo / rel)}
        for rel in LINEAGE_FILES
        if (repo / rel).exists()
    ]
    body: dict[str, Any] = {
        "module": module,
        "version": meta["version"],
        "git_commit": _commit(repo),
        "artifacts": artifacts,
        "lineage": lineage,
        "gate": {
            "blocked": gate_decision.get("blocked"),
            "decisions": len(gate_decision.get("decisions", [])),
        }
        if gate_decision
        else None,
    }
    body["bundle_sha256"] = hashlib.sha256(canonical_json(body).encode()).hexdigest()
    return body


def verify(repo: Path, bundle: dict[str, Any]) -> list[str]:
    """Problems with a bundle against the files on disk; empty when it still holds."""
    problems = []
    body = {k: v for k, v in bundle.items() if k != "bundle_sha256"}
    if hashlib.sha256(canonical_json(body).encode()).hexdigest() != bundle.get("bundle_sha256"):
        problems.append("bundle hash does not match its content")
    for a in bundle["artifacts"] + bundle["lineage"]:
        p = repo / a["path"]
        if not p.exists():
            problems.append(f"{a['path']}: missing")
        elif sha256_file(p) != a["sha256"]:
            problems.append(f"{a['path']}: changed since the bundle was made")
    return problems


def dumps(bundle: dict[str, Any]) -> bytes:
    return (json.dumps(bundle, indent=1, sort_keys=True) + "\n").encode()
