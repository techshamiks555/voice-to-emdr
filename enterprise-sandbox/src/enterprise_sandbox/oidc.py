"""A minimal sandbox OpenID Connect provider for the Workbench (local use only).

Authorization code flow with PKCE (S256), RS256-signed ID tokens carrying ``auth_time``
and roles, a JWKS endpoint, and a mandatory append-only audit log of every login,
failed login and token issued. ``prompt=login`` or ``max_age=0`` forces a fresh
password check, which the Workbench uses to re-authenticate a reviewer before signing.

Accounts live in a local file with scrypt password hashes, generated on the machine and
never committed. It is a sandbox identity provider, not a production one, and it must
never be exposed beyond localhost.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str, salt: bytes | None = None) -> dict[str, str]:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(digest).decode()}


def check_password(password: str, record: dict[str, str]) -> bool:
    digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(record["salt"]), **SCRYPT)
    return hmac.compare_digest(digest, base64.b64decode(record["hash"]))


@dataclass
class Account:
    sub: str
    name: str
    roles: list[str]
    password: dict[str, str]
    scripted: bool = False


@dataclass
class Provider:
    issuer: str
    accounts: dict[str, Account]
    audit_path: Path
    clients: dict[str, list[str]] = field(default_factory=dict)  # client_id -> redirect URIs
    key: rsa.RSAPrivateKey = field(default_factory=lambda: rsa.generate_private_key(65537, 2048))
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    kid: str = field(default_factory=lambda: secrets.token_hex(8))

    def audit(self, event: str, **detail: Any) -> None:
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": event,
            **detail,
        }
        with self.audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def jwks(self) -> dict[str, Any]:
        pub = self.key.public_key().public_numbers()

        def b64(n: int) -> str:
            raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

        return {
            "keys": [
                {
                    "kty": "RSA",
                    "kid": self.kid,
                    "use": "sig",
                    "alg": "RS256",
                    "n": b64(pub.n),
                    "e": b64(pub.e),
                }
            ]
        }

    def public_pem(self) -> bytes:
        return self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    def id_token(self, acct: Account, client_id: str, nonce: str | None, auth_time: int) -> str:
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "sub": acct.sub,
            "aud": client_id,
            "iat": now,
            "exp": now + 600,
            "auth_time": auth_time,
            "name": acct.name,
            "roles": acct.roles,
            "scripted": acct.scripted,
        }
        if nonce:
            claims["nonce"] = nonce
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})


def load_accounts(path: Path) -> dict[str, Account]:
    data = json.loads(path.read_text())
    return {k: Account(**v) for k, v in data.items()}


def create_accounts(path: Path, accounts: dict[str, tuple[str, list[str], bool]]) -> dict[str, str]:
    """Create local accounts with generated passwords; returns the passwords once."""
    out, secrets_out = {}, {}
    for sub, (name, roles, scripted) in accounts.items():
        pw = secrets.token_urlsafe(18)
        secrets_out[sub] = pw
        out[sub] = {
            "sub": sub,
            "name": name,
            "roles": roles,
            "password": hash_password(pw),
            "scripted": scripted,
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2))
    os.chmod(path, 0o600)
    return secrets_out


def _verifier_ok(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    return hmac.compare_digest(base64.urlsafe_b64encode(digest).rstrip(b"=").decode(), challenge)


def create_app(provider: Provider) -> FastAPI:
    app = FastAPI(title="Sandbox OIDC provider (local only)")
    app.state.provider = provider

    @app.get("/.well-known/openid-configuration")
    def discovery() -> dict[str, Any]:
        i = provider.issuer
        return {
            "issuer": i,
            "authorization_endpoint": f"{i}/authorize",
            "token_endpoint": f"{i}/token",
            "jwks_uri": f"{i}/jwks",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "code_challenge_methods_supported": ["S256"],
        }

    @app.get("/jwks")
    def jwks() -> dict[str, Any]:
        return provider.jwks()

    def check_client(client_id: str, redirect_uri: str) -> None:
        if redirect_uri not in provider.clients.get(client_id, []):
            raise HTTPException(400, "unknown client or redirect URI")

    @app.get("/authorize", response_class=HTMLResponse)
    def authorize(
        client_id: str,
        redirect_uri: str,
        state: str,
        code_challenge: str,
        code_challenge_method: str = "S256",
        nonce: str = "",
        login_hint: str = "",
    ) -> str:
        check_client(client_id, redirect_uri)
        if code_challenge_method != "S256":
            raise HTTPException(400, "PKCE S256 required")
        hidden = "".join(
            f'<input type="hidden" name="{k}" value="{html.escape(v)}">'
            for k, v in {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": code_challenge,
                "nonce": nonce,
            }.items()
        )
        return (
            "<!doctype html><title>Sign in (sandbox)</title><h1>Sandbox sign-in</h1>"
            "<p>Local demonstration identity provider.</p><form method='post'>"
            f"{hidden}<label>User <input name='username' value='{html.escape(login_hint)}'>"
            "</label><label>Password <input type='password' name='password'></label>"
            "<button>Sign in</button></form>"
        )

    @app.post("/authorize")
    def login(
        client_id: str = Form(),
        redirect_uri: str = Form(),
        state: str = Form(),
        code_challenge: str = Form(),
        nonce: str = Form(""),
        username: str = Form(),
        password: str = Form(),
    ) -> RedirectResponse:
        check_client(client_id, redirect_uri)
        acct = provider.accounts.get(username)
        if acct is None or not check_password(password, acct.password):
            provider.audit("login_failed", sub=username, client_id=client_id)
            raise HTTPException(401, "invalid credentials")
        code = secrets.token_urlsafe(24)
        provider.codes[code] = {
            "sub": acct.sub,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "challenge": code_challenge,
            "nonce": nonce,
            "auth_time": int(time.time()),
            "expires": time.time() + 120,
        }
        provider.audit("login", sub=acct.sub, client_id=client_id, scripted=acct.scripted)
        return RedirectResponse(
            f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=303
        )

    @app.post("/token")
    def token(
        grant_type: str = Form(),
        code: str = Form(),
        redirect_uri: str = Form(),
        client_id: str = Form(),
        code_verifier: str = Form(),
    ) -> dict[str, Any]:
        entry = provider.codes.pop(code, None)
        if (
            grant_type != "authorization_code"
            or entry is None
            or entry["expires"] < time.time()
            or entry["client_id"] != client_id
            or entry["redirect_uri"] != redirect_uri
            or not _verifier_ok(code_verifier, entry["challenge"])
        ):
            provider.audit("token_refused", client_id=client_id)
            raise HTTPException(400, "invalid grant")
        acct = provider.accounts[entry["sub"]]
        tok = provider.id_token(acct, client_id, entry["nonce"], entry["auth_time"])
        provider.audit("token_issued", sub=acct.sub, client_id=client_id)
        return {"id_token": tok, "token_type": "Bearer", "expires_in": 600}

    return app


def verify_id_token(token: str, public_pem: bytes, issuer: str, client_id: str) -> dict[str, Any]:
    claims: dict[str, Any] = jwt.decode(
        token, public_pem, algorithms=["RS256"], audience=client_id, issuer=issuer
    )
    return claims


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    return verifier, challenge
