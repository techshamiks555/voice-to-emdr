"""`sandbox serve` end to end over real sockets: sign in, review, sign, export.

The account is a fixture labelled as scripted, in a throwaway database; its password is
generated for the run and never written anywhere in clear.
"""

import secrets
import socket
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from enterprise_sandbox import oidc
from enterprise_sandbox.serve import add_user, start
from recordkit.testing import throwaway_postgres


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    runtime = tmp_path_factory.mktemp("runtime")
    password = secrets.token_urlsafe(18)
    add_user(
        runtime / "oidc" / "users.json",
        "reviewer-scripted",
        "Scripted Reviewer (fixture)",
        "reviewer",
        password,
        scripted=True,
    )
    ports = {k: free_port() for k in ("workbench", "oidc", "gateway", "rest", "soap")}
    with throwaway_postgres() as dsn:
        s = start(dsn, runtime, ports=ports)
        yield s, password, runtime
        s.stop()


def test_add_user_stores_only_a_hash(tmp_path):
    users = tmp_path / "users.json"
    add_user(users, "a", "A", "approver", "correct horse battery")
    text = users.read_text()
    assert "correct horse battery" not in text
    assert oidc.check_password("correct horse battery", oidc.load_accounts(users)["a"].password)
    with pytest.raises(ValueError, match="12 characters"):
        add_user(users, "b", "B", "reviewer", "short")


def test_served_stack_signs_in_and_exports_only_after_signing(stack):
    s, password, runtime = stack
    assert s.seeded_cases == 5
    wb = httpx.Client(base_url=s.urls["workbench"], timeout=30)
    r = wb.get("/login", follow_redirects=False)
    login = urlparse(r.headers["location"])
    q = {k: v[0] for k, v in parse_qs(login.query).items()}
    form = {k: q[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "nonce")}
    r = httpx.post(
        f"{s.urls['oidc']}/authorize",
        data={**form, "username": "reviewer-scripted", "password": password},
        follow_redirects=False,
    )
    cb = urlparse(r.headers["location"])
    r = wb.get(f"/callback?{cb.query}", follow_redirects=False)
    assert r.status_code == 303
    cases = wb.get("/cases").text
    rid = cases.split("/cases/")[1].split('"')[0].split("'")[0]
    assert wb.post(f"/cases/{rid}/export").status_code == 409
    wb.post(f"/cases/{rid}/sign", data={"meaning": "approval"}, follow_redirects=False)
    ok = wb.post(f"/cases/{rid}/export")
    assert ok.status_code == 200 and ok.json()["gateway_status"] == 200
    # The legacy REST service is up with its rate limit.
    assert httpx.get(f"{s.urls['rest']}/events/count").status_code in (200, 429)
    assert (runtime / "drop" / "mdrfoi_base.txt").exists()
    assert password not in (runtime / "oidc" / "audit.jsonl").read_text()
