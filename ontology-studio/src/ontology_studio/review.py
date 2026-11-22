"""Human review of change requests through recordkit.

A change request is stored as a recordkit record of kind ``change_request``. Its first
version holds the request and its validation (gates, impact analysis, diff, next version).
Approval is an e-signature by a human who re-authenticates with a passphrase; a breaking
change needs two distinct approvers. The AI never signs: the database refuses signatures
from AI actors. Applying a request records an export of its latest version, which the
database refuses unless the required approvals are bound to that exact version; only then
is the new release written. Passphrase hashes live in ``.runtime`` and are never committed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import uuid
from pathlib import Path
from typing import Any

from ontology_studio.changes import ChangeRequest
from ontology_studio.studio import Studio, Validation
from recordkit.records import Records

SCRYPT = {"n": 2**14, "r": 8, "p": 1}


class Reviewers:
    """Local reviewer accounts: display name and an scrypt hash of a passphrase."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _load(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.path.read_text()) if self.path.exists() else {}
        return data

    def add(
        self, actor_id: str, display_name: str, passphrase: str, *, scripted: bool = False
    ) -> None:
        if len(passphrase) < 12:
            raise ValueError("passphrase must have at least 12 characters")
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(passphrase.encode(), salt=salt, **SCRYPT)
        data = self._load()
        data[actor_id] = {
            "display_name": display_name,
            "scripted": scripted,
            "salt": base64.b64encode(salt).decode(),
            "hash": base64.b64encode(digest).decode(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2))
        os.chmod(self.path, 0o600)

    def authenticate(self, actor_id: str, passphrase: str) -> dict[str, Any]:
        entry = self._load().get(actor_id)
        if entry is None:
            raise PermissionError(f"unknown reviewer {actor_id}")
        digest = hashlib.scrypt(passphrase.encode(), salt=base64.b64decode(entry["salt"]), **SCRYPT)
        if not hmac.compare_digest(digest, base64.b64decode(entry["hash"])):
            raise PermissionError("re-authentication failed")
        return entry


def ensure_author(records: Records, cr: ChangeRequest) -> None:
    if cr.author_type == "ai":
        if not cr.model_snapshot_id or not cr.prompt_sha256:
            raise ValueError("an AI-authored change request needs a model snapshot and prompt hash")
        records.ensure_actor(
            cr.author_id, "ai", cr.author_id, model_snapshot_id=cr.model_snapshot_id
        )
    else:
        records.ensure_actor(cr.author_id, "human", cr.author_id)


def submit(records: Records, v: Validation) -> uuid.UUID:
    cr = v.cr
    ensure_author(records, cr)
    records.ensure_actor("system:ontology-studio", "system", "Ontology Studio gates")
    rid = records.create_record("change_request", "system:ontology-studio", synthetic=False)
    content = {"change_request": json.loads(cr.model_dump_json()), "validation": v.summary()}
    records.add_version(
        rid,
        content,
        cr.author_id,
        required_approvals=2 if v.breaking else 1,
        prompt_sha256=cr.prompt_sha256,
    )
    records.audit(
        rid,
        cr.author_id,
        "propose",
        field_path="change_request",
        new_value={"cr_id": cr.cr_id, "digest": cr.digest()},
        reason=cr.rationale,
        model_snapshot_id=cr.model_snapshot_id,
        prompt_sha256=cr.prompt_sha256,
    )
    records.audit(
        rid,
        "system:ontology-studio",
        "note",
        field_path="gates",
        new_value={
            "passed": v.gates.passed,
            "failures": v.gates.failures,
            "warnings": v.gates.warnings,
            "next_version": v.next_version,
            "breaking": v.breaking,
        },
    )
    return rid


def approve(
    records: Records, reviewers: Reviewers, record_id: uuid.UUID, actor_id: str, passphrase: str
) -> None:
    entry = reviewers.authenticate(actor_id, passphrase)
    records.ensure_actor(actor_id, "human", entry["display_name"], scripted=entry["scripted"])
    version = records.version(record_id)
    if not version.content["validation"]["passed"]:
        raise RuntimeError("a change request that fails its gates cannot be approved")
    method = "passphrase re-authentication" + (" (scripted fixture)" if entry["scripted"] else "")
    records.sign(record_id, version.version, actor_id, entry["display_name"], "approval", method)


def apply(studio: Studio, records: Records, record_id: uuid.UUID, actor_id: str) -> str:
    """Publish the approved change as a new release; fails closed without approvals."""
    version = records.version(record_id)
    cr = ChangeRequest.model_validate(version.content["change_request"])
    v = studio.validate(cr)
    if not v.passed:
        raise RuntimeError(f"gates fail on the current release: {v.gates.failures}")
    if v.next_version != version.content["validation"]["next_version"]:
        raise RuntimeError("the release this request was reviewed against has moved")
    pack = json.dumps(v.summary(), sort_keys=True).encode()
    sha = hashlib.sha256(pack).hexdigest()
    records.register_artifact(
        sha, "ontology_release", f"urn:v2e:release:{v.next_version}", len(pack)
    )
    records.export(record_id, sha, actor_id, f"ontology release {v.next_version}")
    new_version = studio.publish(v)
    records.audit(
        record_id,
        actor_id,
        "apply",
        field_path="release",
        new_value={
            "version": new_version,
            "release_hash": studio.releases.index()["releases"][new_version]["release_hash"],
        },
    )
    return new_version
