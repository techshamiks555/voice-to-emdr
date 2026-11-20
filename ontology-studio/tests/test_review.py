"""Signed review of change requests against a throwaway PostgreSQL server."""

import psycopg
import pytest

from ontology_studio import review
from ontology_studio.changes import ChangeRequest
from ontology_studio.studio import Studio
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records
from recordkit.testing import throwaway_postgres

SNAP = "ollama/fixture:1b@sha256:" + "0" * 64 + "#Q4_K_M"


@pytest.fixture(scope="module")
def dsn():
    with throwaway_postgres() as url:
        with connect(url) as conn:
            migrate(conn)
        yield url


@pytest.fixture
def records(dsn):
    conn = connect(dsn, autocommit=True)
    use_app_role(conn)
    yield Records(conn)
    conn.close()


@pytest.fixture
def reviewers(tmp_path):
    r = review.Reviewers(tmp_path / "reviewers.json")
    r.add(
        "human:alice-scripted",
        "Alice Reviewer (scripted fixture)",
        "alice passphrase 1",
        scripted=True,
    )
    r.add(
        "human:bob-scripted", "Bob Approver (scripted fixture)", "bob passphrase 22", scripted=True
    )
    return r


def ai_cr(cr_id, *ops):
    return ChangeRequest.model_validate(
        {
            "cr_id": cr_id,
            "base_release": "0.1.0",
            "author_id": "ai:enrichment",
            "author_type": "ai",
            "model_snapshot_id": SNAP,
            "prompt_sha256": "a" * 64,
            "rationale": "synonym seen in complaint narratives",
            "operations": list(ops),
            "evidence": [{"source": "synthetic narrative", "quote": "pump jammed"}],
        }
    )


def test_ai_proposal_needs_a_human_signature_before_it_is_applied(module_root, records, reviewers):
    st = Studio(module_root)
    st.init()
    v = st.validate(
        ai_cr(
            "cr-ai-1",
            {"op": "set_label", "code": "A0506", "label": "Synthetic stuck", "kind": "alt"},
        )
    )
    rid = review.submit(records, v)
    with pytest.raises(psycopg.Error, match="export refused"):
        review.apply(st, records, rid, "human:alice-scripted")
    assert st.current == "0.1.0"
    with pytest.raises(psycopg.Error, match="only human"):
        records.sign(rid, 1, "ai:enrichment", "ai:enrichment", "approval", "none")
    with pytest.raises(PermissionError):
        review.approve(records, reviewers, rid, "human:alice-scripted", "wrong passphrase!")
    review.approve(records, reviewers, rid, "human:alice-scripted", "alice passphrase 1")
    assert review.apply(st, records, rid, "human:alice-scripted") == "0.2.0"
    actions = [e["action"] for e in records.audit_trail(rid)]
    assert actions[:3] == ["create", "version", "propose"] and "sign" in actions
    assert actions[-2:] == ["export", "apply"]


def test_breaking_change_needs_two_distinct_approvers(module_root, records, reviewers):
    st = Studio(module_root)
    st.init()
    v = st.validate(
        ai_cr("cr-ai-2", {"op": "deprecate", "code": "A090808", "replaced_by": "A0908"})
    )
    assert v.breaking
    rid = review.submit(records, v)
    review.approve(records, reviewers, rid, "human:alice-scripted", "alice passphrase 1")
    with pytest.raises(psycopg.Error, match="1 of 2"):
        review.apply(st, records, rid, "human:alice-scripted")
    review.approve(records, reviewers, rid, "human:bob-scripted", "bob passphrase 22")
    assert review.apply(st, records, rid, "human:bob-scripted") == "1.0.0"


def test_failing_request_cannot_be_approved(module_root, records, reviewers):
    st = Studio(module_root)
    st.init()
    v = st.validate(ai_cr("cr-ai-3", {"op": "delete_concept", "code": "A140801"}))
    assert not v.passed
    rid = review.submit(records, v)
    with pytest.raises(RuntimeError, match="fails its gates"):
        review.approve(records, reviewers, rid, "human:alice-scripted", "alice passphrase 1")
