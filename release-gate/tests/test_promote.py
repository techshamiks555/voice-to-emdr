"""Promotion and rollback refuse to move without a human signature (throwaway PostgreSQL).

The signer is a fixture account labelled as scripted.
"""

import psycopg
import pytest

from recordkit.artifacts import ArtifactStore
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records
from recordkit.testing import throwaway_postgres
from release_gate.promote import Desk, PromotionError

HUMAN = "approver-scripted"


@pytest.fixture(scope="module")
def dsn():
    with throwaway_postgres() as url:
        with connect(url) as conn:
            migrate(conn)
        yield url


def bundle(version, blocked=False):
    return {
        "module": "mod",
        "version": version,
        "bundle_sha256": version * 8,
        "artifacts": [],
        "gate": {"blocked": blocked, "decisions": 3},
    }


def test_promotion_and_rollback_need_signatures(dsn, tmp_path):
    conn = connect(dsn, autocommit=True)
    use_app_role(conn)
    records = Records(conn)
    records.ensure_actor(HUMAN, "human", "Scripted Approver (fixture)", scripted=True)
    desk = Desk(records, ArtifactStore(tmp_path / "artifacts"), tmp_path / "registry.json")
    with pytest.raises(PromotionError):
        desk.submit(bundle("0.9.0", blocked=True))
    r1 = desk.submit(bundle("1.0.0"))
    assert desk.status(r1)["awaiting_approval"] is True
    with pytest.raises(psycopg.Error):
        desk.promote(r1, "production", HUMAN)
    v = records.version(r1)
    records.sign(r1, v.version, HUMAN, "Scripted Approver (fixture)", "approval", "fixture")
    assert desk.promote(r1, "production", HUMAN)["action"] == "promote"
    r2 = desk.submit(bundle("1.1.0"))
    records.sign(r2, 1, HUMAN, "Scripted Approver (fixture)", "approval", "fixture")
    desk.promote(r2, "production", HUMAN)
    # Rolling back to 1.0.0 needs a prepared rollback version with its own signature.
    with pytest.raises(PromotionError):
        desk.rollback(r1, "production", HUMAN)
    n = desk.prepare_rollback(r1, "production", "canary regression in 1.1.0", HUMAN)
    with pytest.raises(psycopg.Error):
        desk.rollback(r1, "production", HUMAN)
    records.sign(r1, n, HUMAN, "Scripted Approver (fixture)", "approval", "fixture")
    entry = desk.rollback(r1, "production", HUMAN)
    assert entry["action"] == "rollback" and entry["version"] == n
    actions = [e["action"] for e in records.audit_trail(r1)]
    assert actions.count("export") == 2
    conn.close()
