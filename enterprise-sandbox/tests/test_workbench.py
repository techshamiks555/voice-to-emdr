"""Workbench end to end: OIDC sign-in, review, signatures, fail-closed export.

Runs against a throwaway PostgreSQL container, the sandbox OIDC provider and the eMDR
gateway mock, all in process. The reviewer and approver are fixture accounts labelled as
scripted; their passwords are generated for the test and never written to the repository.
"""

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from enterprise_sandbox import oidc
from enterprise_sandbox.services.apps import gateway_app
from enterprise_sandbox.workbench.app import create_app
from enterprise_sandbox.workbench.seed import (
    FIXTURE_ACTOR,
    cards_by_kind,
    context_for,
    synthetic_case,
)
from enterprise_sandbox.workbench.store import User, Workbench, WorkbenchError
from recordkit.artifacts import ArtifactStore
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records
from recordkit.testing import throwaway_postgres

ISSUER = "http://oidc.local"
CLIENT = "workbench"
REDIRECT = "http://workbench.local/callback"


@pytest.fixture(scope="module")
def dsn():
    with throwaway_postgres() as url:
        with connect(url) as conn:
            migrate(conn)
        yield url


@pytest.fixture
def stack(dsn, tmp_path):
    conn = connect(dsn, autocommit=True)
    use_app_role(conn)
    records = Records(conn)
    records.ensure_actor(FIXTURE_ACTOR, "system", "Fixture extraction from synthetic gold")
    wb = Workbench(records, ArtifactStore(tmp_path / "artifacts"))
    passwords = oidc.create_accounts(
        tmp_path / "users.json",
        {
            "reviewer-scripted": ("Scripted Reviewer (fixture)", ["reviewer"], True),
            "approver-scripted": ("Scripted Approver (fixture)", ["approver"], True),
        },
    )
    provider = oidc.Provider(
        ISSUER,
        oidc.load_accounts(tmp_path / "users.json"),
        tmp_path / "oidc-audit.jsonl",
        clients={CLIENT: [REDIRECT]},
    )
    idp = TestClient(oidc.create_app(provider))
    gw = TestClient(gateway_app())

    def exchange(code, verifier):
        r = idp.post(
            "/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT,
                "client_id": CLIENT,
                "code_verifier": verifier,
            },
        )
        r.raise_for_status()
        return r.json()

    def send(xml):
        r = gw.post("/emdr", content=xml)
        return r.status_code, r.content

    app = create_app(
        wb,
        issuer=ISSUER,
        client_id=CLIENT,
        redirect_uri=REDIRECT,
        public_pem=provider.public_pem(),
        exchange=exchange,
        send=send,
    )
    yield {"wb": wb, "app": app, "idp": idp, "passwords": passwords, "provider": provider}
    conn.close()


def sign_in(stack, who):
    client = TestClient(stack["app"], base_url="http://workbench.local")
    r = client.get("/login", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["prompt"] == ["login"] and q["code_challenge_method"] == ["S256"]
    form = {k: q[k][0] for k in ("client_id", "redirect_uri", "state", "code_challenge", "nonce")}
    r = stack["idp"].post(
        "/authorize",
        data={**form, "username": who, "password": stack["passwords"][who]},
        follow_redirects=False,
    )
    cb = parse_qs(urlparse(r.headers["location"]).query)
    r = client.get(
        "/callback", params={"code": cb["code"][0], "state": cb["state"][0]}, follow_redirects=False
    )
    assert r.status_code == 303
    return client


def new_case(stack, kind):
    card = cards_by_kind()[kind][0]
    case, transcript = synthetic_case(card)
    return stack["wb"].create(
        case, transcript, b"RIFF synthetic audio", context_for(card), FIXTURE_ACTOR
    )


def test_export_fails_closed_until_the_current_version_is_signed(stack):
    rid = new_case(stack, "serious_injury")
    reviewer = sign_in(stack, "reviewer-scripted")
    page = reviewer.get(f"/cases/{rid}").text
    assert "rule-derived" in page and "<mark>" in page and "Audio SHA-256" in page
    assert reviewer.post(f"/cases/{rid}/export").status_code == 409  # unsigned
    assert (
        reviewer.post(
            f"/cases/{rid}/sign", data={"meaning": "approval"}, follow_redirects=False
        ).status_code
        == 303
    )
    ok = reviewer.post(f"/cases/{rid}/export")
    assert ok.status_code == 200 and ok.json()["gateway_status"] == 200
    # An edit after signing creates a new, unsigned version: export fails closed again.
    reviewer.post(
        f"/cases/{rid}/fields/device.lot_number",
        data={"action": "edit", "value": "L99999", "reason": "caller corrected the lot"},
        follow_redirects=False,
    )
    assert reviewer.post(f"/cases/{rid}/export").status_code == 409
    trail = stack["wb"].records.audit_trail(rid)
    actor_types = {e["actor_type"] for e in trail}
    assert {"system", "human"} <= actor_types
    assert [e["action"] for e in trail].count("export") == 1


def test_lowering_needs_a_rationale_and_two_distinct_approvers(stack):
    rid = new_case(stack, "five_day")
    _, content = stack["wb"].current(rid)
    assert content["case"]["triage"]["category"] == "five_day_review"
    reviewer = sign_in(stack, "reviewer-scripted")
    assert (
        reviewer.post(
            f"/cases/{rid}/lower",
            data={"category": "thirty_day", "rationale": "short"},
            follow_redirects=False,
        ).status_code
        == 400
    )
    reviewer.post(
        f"/cases/{rid}/lower",
        data={
            "category": "thirty_day",
            "rationale": "remedial action was routine servicing, not a correction",
        },
        follow_redirects=False,
    )
    reviewer.post(f"/cases/{rid}/sign", data={"meaning": "approval"}, follow_redirects=False)
    refused = reviewer.post(f"/cases/{rid}/export")
    assert refused.status_code == 409 and "1 of 2" in refused.text
    approver = sign_in(stack, "approver-scripted")
    approver.post(f"/cases/{rid}/sign", data={"meaning": "approval"}, follow_redirects=False)
    assert approver.post(f"/cases/{rid}/export").status_code == 200


def test_stale_login_must_reauthenticate_before_signing(stack):
    rid = new_case(stack, "death")
    wb = stack["wb"]
    stale = User(
        "reviewer-scripted", "Scripted Reviewer (fixture)", ["reviewer"], auth_time=0, scripted=True
    )
    with pytest.raises(WorkbenchError, match="re-authenticate"):
        wb.sign(rid, stale, "approval")
    with pytest.raises(WorkbenchError, match="reason"):
        wb.update_fact(rid, stale, "device.lot_number", value="x", reason="")


def test_oidc_audit_log_records_every_login(stack):
    sign_in(stack, "reviewer-scripted")
    log = (stack["provider"].audit_path).read_text()
    assert '"event": "login"' in log and '"event": "token_issued"' in log
    bad = stack["idp"].post(
        "/authorize",
        data={
            "client_id": CLIENT,
            "redirect_uri": REDIRECT,
            "state": "s",
            "code_challenge": "c",
            "nonce": "n",
            "username": "reviewer-scripted",
            "password": "wrong",
        },
    )
    assert bad.status_code == 401 and "login_failed" in stack["provider"].audit_path.read_text()


def test_intake_api_needs_its_token_and_creates_an_unsigned_case(stack):
    import hashlib
    import uuid

    card = cards_by_kind()["serious_injury"][0]
    case, transcript = synthetic_case(card)
    app = create_app(
        stack["wb"],
        issuer=ISSUER,
        client_id=CLIENT,
        redirect_uri=REDIRECT,
        public_pem=stack["provider"].public_pem(),
        exchange=lambda c, v: {},
        send=lambda xml: (200, b""),
        intake_token_sha256=hashlib.sha256(b"intake-test-token").hexdigest(),
    )
    client = TestClient(app)
    body = {
        "case": case.model_dump(mode="json"),
        "transcript": transcript.model_dump(mode="json"),
        "context": context_for(card),
    }
    assert client.post("/api/intake", json=body).status_code == 401
    bad = {"Authorization": "Bearer wrong-token"}
    assert client.post("/api/intake", json=body, headers=bad).status_code == 401
    ok = client.post(
        "/api/intake", json=body, headers={"Authorization": "Bearer intake-test-token"}
    )
    assert ok.status_code == 200
    rid = ok.json()["record_id"]
    assert ok.json()["triage"]["category"] == card.expected_category
    state = stack["wb"].records.signature_state(uuid.UUID(rid))
    assert state["exportable"] is False
