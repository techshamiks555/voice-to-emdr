"""Promotion and rollback through recordkit: nothing moves without a human signature.

A release is a recordkit record whose version holds the bundle; the bundle bytes are a
write-once artifact. Promotion is an export of the signed current version to a registry
environment, and the database refuses the export when the version lacks its approval.
A rollback adds a new version to the release being restored, stating what it replaces
and why, so it needs its own signature before the registry pointer moves back. The AI
and the gate never sign; they submit and wait.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from recordkit.artifacts import ArtifactStore
from recordkit.records import Records
from release_gate.bundle import dumps

GATE_ACTOR = "system:release-gate"


class PromotionError(RuntimeError):
    pass


class Desk:
    def __init__(self, records: Records, artifacts: ArtifactStore, registry: Path) -> None:
        self.records = records
        self.artifacts = artifacts
        self.registry = registry
        records.ensure_actor(GATE_ACTOR, "system", "Release gate")

    def submit(self, bundle: dict[str, Any]) -> uuid.UUID:
        gate = bundle.get("gate")
        if not gate or gate.get("blocked") is not False:
            raise PromotionError("a bundle needs a passing gate decision before submission")
        data = dumps(bundle)
        sha = self.artifacts.put(data)
        self.records.register_artifact(sha, "release_bundle", self.artifacts.uri(sha), len(data))
        rid = self.records.create_record("release", GATE_ACTOR, synthetic=False)
        self.records.link_artifact(rid, sha, "bundle")
        self.records.add_version(
            rid, {"bundle": bundle, "bundle_artifact": sha, "action": "promote"}, GATE_ACTOR
        )
        return rid

    def status(self, rid: uuid.UUID) -> dict[str, Any]:
        state = self.records.signature_state(rid)
        state["awaiting_approval"] = not state["exportable"]
        return state

    def _pointer(self) -> dict[str, Any]:
        if self.registry.exists():
            data: dict[str, Any] = json.loads(self.registry.read_text())
            return data
        return {"current": {}, "history": []}

    def _move(self, environment: str, rid: uuid.UUID, by: str, action: str) -> dict[str, Any]:
        v = self.records.version(rid)
        content = v.content
        export_id = self.records.export(
            rid, content["bundle_artifact"], by, f"registry:{environment}"
        )
        reg = self._pointer()
        entry = {
            "environment": environment,
            "record_id": str(rid),
            "version": v.version,
            "content_sha256": v.content_sha256,
            "bundle_sha256": content["bundle"]["bundle_sha256"],
            "module": content["bundle"]["module"],
            "action": action,
            "by": by,
            "export_id": str(export_id),
            "at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        reg["current"][environment] = entry
        reg["history"].append(entry)
        self.registry.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.registry.with_suffix(".tmp")
        tmp.write_text(json.dumps(reg, indent=1, sort_keys=True) + "\n")
        tmp.replace(self.registry)
        return entry

    def promote(self, rid: uuid.UUID, environment: str, by: str) -> dict[str, Any]:
        """Export the signed current version; the database refuses an unsigned one."""
        if self.records.version(rid).content.get("action") != "promote":
            raise PromotionError("the current version is not a promotion request")
        return self._move(environment, rid, by, "promote")

    def prepare_rollback(self, to_rid: uuid.UUID, environment: str, reason: str, by: str) -> int:
        """Add a rollback version to the release being restored; it needs a new signature."""
        current = self._pointer()["current"].get(environment)
        v = self.records.version(to_rid)
        content = {
            **v.content,
            "action": "rollback",
            "replaces": current["record_id"] if current else None,
            "reason": reason,
        }
        return self.records.add_version(to_rid, content, by, reason=reason).version

    def rollback(self, to_rid: uuid.UUID, environment: str, by: str) -> dict[str, Any]:
        """Restore a release; needs a prepared, newer rollback version with its own signature."""
        v = self.records.version(to_rid)
        if v.content.get("action") != "rollback":
            raise PromotionError("prepare_rollback first: the current version is not a rollback")
        exported = [e for e in self.records.audit_trail(to_rid) if e["action"] == "export"]
        if exported and int(exported[-1]["new_value"]["version"]) >= v.version:
            raise PromotionError("this rollback version was already exported")
        return self._move(environment, to_rid, by, "rollback")
