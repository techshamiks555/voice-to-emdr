"""Record operations: versions, audit entries, signatures and exports.

Content is stored as canonical JSON text (sorted keys, no extra whitespace) and its
SHA-256 is checked by the database, so a signature binds to exact bytes. Nothing is ever
updated or deleted: an edit is a new version, and the database rejects UPDATE, DELETE
and TRUNCATE on every records table.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import psycopg
from psycopg.types.json import Jsonb

ActorType = Literal["human", "ai", "system"]
Meaning = Literal["review", "approval", "responsibility"]


def canonical(content: Any) -> str:
    return json.dumps(
        content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Version:
    record_id: uuid.UUID
    version: int
    content: dict[str, Any]
    content_sha256: str
    created_by: str
    reason: str | None
    required_approvals: int
    created_at: datetime


@dataclass(frozen=True)
class Signature:
    signature_id: uuid.UUID
    record_id: uuid.UUID
    version: int
    content_sha256: str
    signer_id: str
    printed_name: str
    signed_at: datetime
    meaning: str


class Records:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def ensure_actor(
        self,
        actor_id: str,
        actor_type: ActorType,
        display_name: str,
        model_snapshot_id: str | None = None,
        scripted: bool = False,
    ) -> None:
        self.conn.execute(
            "INSERT INTO actor (actor_id, actor_type, display_name, model_snapshot_id, scripted)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (actor_id) DO NOTHING",
            (actor_id, actor_type, display_name, model_snapshot_id, scripted),
        )

    def create_record(
        self,
        kind: str,
        created_by: str,
        *,
        synthetic: bool,
        aware_at: datetime | None = None,
        record_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        rid = record_id or uuid.uuid4()
        self.conn.execute(
            "INSERT INTO record (record_id, kind, aware_at, synthetic, created_by)"
            " VALUES (%s, %s, %s, %s, %s)",
            (rid, kind, aware_at, synthetic, created_by),
        )
        self.audit(rid, created_by, "create", new_value={"kind": kind, "synthetic": synthetic})
        return rid

    def add_version(
        self,
        record_id: uuid.UUID,
        content: dict[str, Any],
        created_by: str,
        *,
        reason: str | None = None,
        required_approvals: int = 1,
        prompt_sha256: str | None = None,
    ) -> Version:
        text = canonical(content)
        digest = content_hash(text)
        row = self.conn.execute(
            "SELECT coalesce(max(version), 0) FROM record_version WHERE record_id = %s",
            (record_id,),
        ).fetchone()
        assert row is not None
        number = int(row[0]) + 1
        self.conn.execute(
            "INSERT INTO record_version (record_id, version, content_text, content,"
            " content_sha256, created_by, reason, required_approvals)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                record_id,
                number,
                text,
                Jsonb(json.loads(text)),
                digest,
                created_by,
                reason,
                required_approvals,
            ),
        )
        self.audit(
            record_id,
            created_by,
            "version",
            field_path="version",
            new_value={"version": number, "content_sha256": digest},
            reason=reason,
            prompt_sha256=prompt_sha256,
        )
        return self.version(record_id, number)

    def audit(
        self,
        record_id: uuid.UUID,
        actor_id: str,
        action: str,
        *,
        field_path: str | None = None,
        old_value: Any = None,
        new_value: Any = None,
        reason: str | None = None,
        model_snapshot_id: str | None = None,
        prompt_sha256: str | None = None,
    ) -> int:
        """Append an audit entry; the database sets its sequence, time and hash."""
        row = self.conn.execute(
            "INSERT INTO audit_event (record_id, actor_id, actor_type, action, field_path,"
            " old_value, new_value, reason, model_snapshot_id, prompt_sha256, at, seq,"
            " prev_hash, hash)"
            " VALUES (%s, %s, '', %s, %s, %s, %s, %s, %s, %s, now(), 0, %s, %s) RETURNING seq",
            (
                record_id,
                actor_id,
                action,
                field_path,
                None if old_value is None else Jsonb(old_value),
                None if new_value is None else Jsonb(new_value),
                reason,
                model_snapshot_id,
                prompt_sha256,
                "0" * 64,
                "0" * 64,
            ),
        ).fetchone()
        assert row is not None
        return int(row[0])

    def version(self, record_id: uuid.UUID, number: int | None = None) -> Version:
        sql = (
            "SELECT record_id, version, content, content_sha256, created_by, reason,"
            " required_approvals, created_at FROM record_version WHERE record_id = %s"
        )
        params: tuple[Any, ...] = (record_id,)
        if number is None:
            sql += " ORDER BY version DESC LIMIT 1"
        else:
            sql += " AND version = %s"
            params += (number,)
        row = self.conn.execute(sql, params).fetchone()
        if row is None:
            raise LookupError(f"no version for record {record_id}")
        return Version(*row)

    def sign(
        self,
        record_id: uuid.UUID,
        version: int,
        signer_id: str,
        printed_name: str,
        meaning: Meaning,
        auth_method: str,
    ) -> Signature:
        """Sign one exact version. The caller must have re-authenticated the signer."""
        v = self.version(record_id, version)
        sid = uuid.uuid4()
        self.conn.execute(
            "INSERT INTO e_signature (signature_id, record_id, version, content_sha256,"
            " signer_id, printed_name, meaning, auth_method)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                sid,
                record_id,
                version,
                v.content_sha256,
                signer_id,
                printed_name,
                meaning,
                auth_method,
            ),
        )
        return self.signatures(record_id, version, signature_id=sid)[0]

    def signatures(
        self,
        record_id: uuid.UUID,
        version: int | None = None,
        *,
        signature_id: uuid.UUID | None = None,
    ) -> list[Signature]:
        sql = (
            "SELECT signature_id, record_id, version, content_sha256, signer_id, printed_name,"
            " signed_at, meaning FROM e_signature WHERE record_id = %s"
        )
        params: list[Any] = [record_id]
        if version is not None:
            sql += " AND version = %s"
            params.append(version)
        if signature_id is not None:
            sql += " AND signature_id = %s"
            params.append(signature_id)
        rows = self.conn.execute(sql + " ORDER BY signed_at", params).fetchall()
        return [Signature(*r) for r in rows]

    def signature_state(self, record_id: uuid.UUID) -> dict[str, Any]:
        """Is the latest version signed with enough approvals? Read-only summary."""
        v = self.version(record_id)
        approvals = {
            s.signer_id
            for s in self.signatures(record_id, v.version)
            if s.meaning == "approval" and s.content_sha256 == v.content_sha256
        }
        return {
            "version": v.version,
            "content_sha256": v.content_sha256,
            "approvals": sorted(approvals),
            "required": v.required_approvals,
            "exportable": len(approvals) >= v.required_approvals,
        }

    def register_artifact(self, sha256: str, kind: str, uri: str, size: int) -> None:
        self.conn.execute(
            "INSERT INTO artifact (sha256, kind, uri, bytes) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (sha256) DO NOTHING",
            (sha256, kind, uri, size),
        )

    def link_artifact(self, record_id: uuid.UUID, sha256: str, role: str) -> None:
        self.conn.execute(
            "INSERT INTO record_artifact (record_id, sha256, role) VALUES (%s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            (record_id, sha256, role),
        )

    def export(
        self, record_id: uuid.UUID, artifact_sha256: str, exported_by: str, destination: str
    ) -> uuid.UUID:
        """Record an export of the latest version; the database refuses it unless signed."""
        v = self.version(record_id)
        eid = uuid.uuid4()
        self.conn.execute(
            "INSERT INTO export_event (export_id, record_id, version, artifact_sha256,"
            " exported_by, destination) VALUES (%s, %s, %s, %s, %s, %s)",
            (eid, record_id, v.version, artifact_sha256, exported_by, destination),
        )
        self.audit(
            record_id,
            exported_by,
            "export",
            new_value={
                "version": v.version,
                "artifact_sha256": artifact_sha256,
                "destination": destination,
            },
        )
        return eid

    def audit_trail(self, record_id: uuid.UUID) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT seq, at, actor_id, actor_type, action, field_path, old_value, new_value,"
            " reason, model_snapshot_id, prompt_sha256, hash FROM audit_event"
            " WHERE record_id = %s ORDER BY seq",
            (record_id,),
        ).fetchall()
        keys = [
            "seq",
            "at",
            "actor_id",
            "actor_type",
            "action",
            "field_path",
            "old_value",
            "new_value",
            "reason",
            "model_snapshot_id",
            "prompt_sha256",
            "hash",
        ]
        return [dict(zip(keys, r, strict=True)) for r in rows]
