"""audit-verify: recompute every audit hash chain and check every signature.

The chain is recomputed in Python from the raw columns, independently of the database
functions that wrote it. Each signature must carry the hash of its version, and each
version's stored hash must match its stored content text.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass, field

import psycopg

ZERO = "0" * 64


def canonical_row(row: dict[str, object]) -> str:
    at = row["at"]
    assert isinstance(at, dt.datetime)
    at_text = at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    parts = [
        str(row["record_id"]),
        str(row["seq"]),
        at_text,
        str(row["actor_id"]),
        str(row["actor_type"]),
        str(row["action"]),
    ]
    for key in (
        "field_path",
        "old_value",
        "new_value",
        "reason",
        "model_snapshot_id",
        "prompt_sha256",
    ):
        v = row[key]
        parts.append("" if v is None else str(v))
    return "|".join(parts)


@dataclass
class VerifyReport:
    records: int = 0
    events: int = 0
    signatures: int = 0
    versions: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify(conn: psycopg.Connection) -> VerifyReport:
    rep = VerifyReport()
    rows = conn.execute(
        "SELECT record_id, seq, at, actor_id, actor_type, action, field_path,"
        " old_value::text, new_value::text, reason, model_snapshot_id, prompt_sha256,"
        " prev_hash, hash FROM audit_event ORDER BY record_id, seq"
    ).fetchall()
    keys = [
        "record_id",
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
        "prev_hash",
        "hash",
    ]
    last: dict[str, tuple[int, str]] = {}
    for values in rows:
        row = dict(zip(keys, values, strict=True))
        rid = str(row["record_id"])
        rep.events += 1
        prev_seq, prev_hash = last.get(rid, (0, ZERO))
        if row["seq"] != prev_seq + 1:
            rep.problems.append(f"{rid}: sequence gap before {row['seq']}")
        if row["prev_hash"] != prev_hash:
            rep.problems.append(f"{rid}#{row['seq']}: prev_hash does not link to the chain")
        expected = hashlib.sha256(f"{prev_hash}|{canonical_row(row)}".encode()).hexdigest()
        if row["hash"] != expected:
            rep.problems.append(f"{rid}#{row['seq']}: hash mismatch")
        last[rid] = (int(row["seq"]), str(row["hash"]))
    rep.records = len(last)
    for v_rid, v_number, text, digest in conn.execute(
        "SELECT record_id, version, content_text, content_sha256 FROM record_version"
    ):
        rep.versions += 1
        if hashlib.sha256(text.encode()).hexdigest() != digest:
            rep.problems.append(f"{v_rid} v{v_number}: content hash mismatch")
    for sid, digest, vdigest, signer_type in conn.execute(
        "SELECT s.signature_id, s.content_sha256, v.content_sha256,"
        " a.actor_type FROM e_signature s JOIN record_version v USING (record_id, version)"
        " JOIN actor a ON a.actor_id = s.signer_id"
    ):
        rep.signatures += 1
        if digest != vdigest:
            rep.problems.append(f"signature {sid}: bound to a different version hash")
        if signer_type != "human":
            rep.problems.append(f"signature {sid}: signer is not human")
    return rep
