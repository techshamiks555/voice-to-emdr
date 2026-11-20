"""Records against a real PostgreSQL server (a throwaway container or RECORDKIT_TEST_DSN)."""

import datetime as dt
import os
import stat
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from recordkit.artifacts import ArtifactStore, ArtifactTampered
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records, canonical, content_hash
from recordkit.testing import throwaway_postgres
from recordkit.verify import verify

TABLES = [
    "actor",
    "artifact",
    "record",
    "record_artifact",
    "record_version",
    "audit_event",
    "e_signature",
    "export_event",
]
AI_SNAP = "ollama/fixture@sha256:" + "0" * 64 + "#none"


@pytest.fixture(scope="session")
def server():
    with throwaway_postgres() as dsn:
        yield dsn


@pytest.fixture
def dsn(server):
    name = f"t_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    info = psycopg.conninfo.conninfo_to_dict(server)
    info["dbname"] = name
    url = psycopg.conninfo.make_conninfo(**info)
    with connect(url) as conn:
        migrate(conn)
    return url


@pytest.fixture
def app(dsn):
    conn = connect(dsn, autocommit=True)
    use_app_role(conn)
    rec = Records(conn)
    rec.ensure_actor("sys", "system", "System")
    rec.ensure_actor("ai", "ai", "Model", model_snapshot_id=AI_SNAP)
    rec.ensure_actor("alice", "human", "Alice Reviewer (fixture)", scripted=True)
    rec.ensure_actor("bob", "human", "Bob Approver (fixture)", scripted=True)
    yield rec
    conn.close()


def new_case(rec: Records):
    rid = rec.create_record(
        "case", "sys", synthetic=True, aware_at=dt.datetime(2026, 11, 20, tzinfo=dt.UTC)
    )
    rec.add_version(rid, {"lot": None, "synthetic": True}, "ai", prompt_sha256="a" * 64)
    return rid


def raises_db(fn, match):
    with pytest.raises(psycopg.Error, match=match):
        fn()


def test_migrations_are_idempotent_and_tamper_checked(dsn):
    with connect(dsn) as conn:
        assert migrate(conn) == []
        conn.execute("UPDATE schema_migrations SET sha256 = repeat('f', 64)")
        conn.commit()
        with pytest.raises(RuntimeError, match="changed after it was applied"):
            migrate(conn)


@pytest.mark.parametrize("as_app", [True, False])
def test_update_delete_truncate_rejected_on_every_table(dsn, app, as_app, tmp_path):
    # Row triggers fire only on rows that exist, so every table gets at least one row.
    rid = new_case(app)
    v = app.version(rid)
    app.sign(rid, v.version, "alice", "Alice Reviewer (fixture)", "approval", "test")
    store = ArtifactStore(tmp_path)
    sha = store.put(b"x")
    app.register_artifact(sha, "other", store.uri(sha), 1)
    app.link_artifact(rid, sha, "audio")
    app.export(rid, sha, "alice", "local eMDR mock")
    conn = connect(dsn, autocommit=True)
    if as_app:
        use_app_role(conn)
    for table in TABLES:
        for stmt in (
            f"UPDATE {table} SET {'kind' if table == 'artifact' else 'record_id'} = "
            f"{'kind' if table == 'artifact' else 'record_id'}",
            f"DELETE FROM {table}",
            f"TRUNCATE {table} CASCADE",
        ):
            if table == "actor":
                stmt = stmt.replace("record_id", "actor_id")
            with pytest.raises(psycopg.Error):
                conn.execute(stmt)
    conn.close()


def test_app_role_grants_are_read_and_append_only(dsn):
    with connect(dsn) as conn:
        for table in TABLES:
            for priv, expected in (
                ("SELECT", True),
                ("INSERT", True),
                ("UPDATE", False),
                ("DELETE", False),
                ("TRUNCATE", False),
            ):
                got = conn.execute(
                    "SELECT has_table_privilege('recordkit_app', %s, %s)", (table, priv)
                ).fetchone()[0]
                assert got is expected, (table, priv)


def test_version_rules(app):
    rid = new_case(app)
    raises_db(lambda: app.add_version(rid, {"lot": "L1"}, "alice"), "needs a reason")
    raises_db(
        lambda: app.add_version(rid, {"lowered_outcome": True}, "alice", reason="r"),
        "two approvals",
    )
    v = app.add_version(rid, {"lot": "L1"}, "alice", reason="heard on the call")
    assert v.version == 2 and v.content_sha256 == content_hash(canonical({"lot": "L1"}))
    text = canonical({"x": 1})
    raises_db(
        lambda: app.conn.execute(
            "INSERT INTO record_version (record_id, version, content_text, content, content_sha256,"
            " created_by) VALUES (%s, 3, %s, %s::jsonb, %s, 'sys')",
            (rid, text, text, "0" * 64),
        ),
        "content_sha256 does not match",
    )
    raises_db(
        lambda: app.conn.execute(
            "INSERT INTO record_version (record_id, version, content_text, content, content_sha256,"
            " created_by) VALUES (%s, 7, %s, %s::jsonb, %s, 'sys')",
            (rid, text, text, content_hash(text)),
        ),
        "must follow",
    )


def test_audit_entries_are_server_timed_chained_and_attributed(app, dsn):
    rid = new_case(app)
    raises_db(lambda: app.audit(rid, "ai", "extract", new_value="x"), "prompt hash")
    seq = app.audit(
        rid, "ai", "extract", field_path="device.lot_number", new_value="L9", prompt_sha256="b" * 64
    )
    app.conn.execute(
        "INSERT INTO audit_event (record_id, actor_id, actor_type, action, at, seq, prev_hash,"
        " hash) VALUES (%s, 'alice', 'ai', 'note', '2000-01-01', 999, %s, %s)",
        (rid, "1" * 64, "2" * 64),
    )
    trail = app.audit_trail(rid)
    assert [e["seq"] for e in trail] == list(range(1, len(trail) + 1))
    ai_entry = trail[seq - 1]
    assert ai_entry["actor_type"] == "ai" and ai_entry["model_snapshot_id"] == AI_SNAP
    assert trail[-1]["actor_type"] == "human"  # the database, not the client, sets it
    assert trail[-1]["at"].year == dt.datetime.now(dt.UTC).year
    with connect(dsn) as conn:
        assert verify(conn).ok


def test_tampering_is_detected_by_audit_verify(app, dsn):
    rid = new_case(app)
    app.audit(rid, "alice", "note", reason="original")
    with connect(dsn, autocommit=True) as su:
        su.execute("ALTER TABLE audit_event DISABLE TRIGGER USER")
        su.execute("UPDATE audit_event SET reason = 'rewritten' WHERE reason = 'original'")
        su.execute("ALTER TABLE audit_event ENABLE TRIGGER USER")
        rep = verify(su)
    assert not rep.ok and any("hash mismatch" in p for p in rep.problems)


def test_signature_rules(app):
    rid = new_case(app)
    v = app.version(rid)
    raises_db(lambda: app.sign(rid, v.version, "ai", "Model", "approval", "x"), "only human")
    raises_db(lambda: app.sign(rid, v.version, "sys", "System", "approval", "x"), "only human")
    raises_db(
        lambda: app.sign(rid, v.version, "alice", "Somebody Else", "approval", "x"), "printed name"
    )
    raises_db(
        lambda: app.conn.execute(
            "INSERT INTO e_signature (signature_id, record_id, version, content_sha256, signer_id,"
            " printed_name, meaning, auth_method) VALUES (%s, %s, %s, %s, 'alice',"
            " 'Alice Reviewer (fixture)', 'approval', 'x')",
            (uuid.uuid4(), rid, v.version, "0" * 64),
        ),
        "does not match the signed version",
    )
    s = app.sign(rid, v.version, "alice", "Alice Reviewer (fixture)", "approval", "x")
    assert s.content_sha256 == v.content_sha256
    assert app.audit_trail(rid)[-1]["action"] == "sign"


def test_export_fails_closed(app, tmp_path: Path):
    store = ArtifactStore(tmp_path)
    sha = store.put(b"<xml synthetic='true'/>")
    app.register_artifact(sha, "emdr_xml", store.uri(sha), 23)
    rid = new_case(app)

    def export():
        return app.export(rid, sha, "alice", "local eMDR mock")

    raises_db(export, "export refused")  # unsigned
    v = app.version(rid)
    app.sign(rid, v.version, "alice", "Alice Reviewer (fixture)", "review", "x")
    raises_db(export, "export refused")  # review is not approval
    app.sign(rid, v.version, "alice", "Alice Reviewer (fixture)", "approval", "x")
    app.add_version(rid, {"lot": "L2", "synthetic": True}, "alice", reason="edit after signing")
    raises_db(export, "export refused")  # edited after signing: new version is unsigned
    v3 = app.version(rid)
    app.sign(rid, v3.version, "alice", "Alice Reviewer (fixture)", "approval", "x")
    assert export()
    assert app.signature_state(rid)["exportable"]


def test_lowered_outcome_needs_two_distinct_approvals(app, tmp_path: Path):
    store = ArtifactStore(tmp_path)
    sha = store.put(b"<xml/>")
    app.register_artifact(sha, "emdr_xml", store.uri(sha), 6)
    rid = new_case(app)
    v = app.add_version(
        rid,
        {"lowered_outcome": True, "rationale": "user error confirmed"},
        "alice",
        reason="lowered from thirty_day",
        required_approvals=2,
    )
    app.sign(rid, v.version, "alice", "Alice Reviewer (fixture)", "approval", "x")
    raises_db(lambda: app.export(rid, sha, "alice", "mock"), "1 of 2")
    app.sign(rid, v.version, "bob", "Bob Approver (fixture)", "approval", "x")
    assert app.export(rid, sha, "bob", "mock")


def test_artifact_store_is_write_once(tmp_path: Path):
    store = ArtifactStore(tmp_path)
    sha = store.put(b"audio bytes")
    assert store.put(b"audio bytes") == sha
    path = store.path_for(sha)
    assert not os.access(path, os.W_OK) or os.geteuid() == 0
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    assert store.get(sha) == b"audio bytes"
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    with pytest.raises(ArtifactTampered):
        store.get(sha)
