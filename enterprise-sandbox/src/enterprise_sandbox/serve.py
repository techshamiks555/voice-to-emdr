"""Run the sandbox enterprise locally: legacy services, OIDC, gateway mock and Workbench.

Every server binds to 127.0.0.1 by default and must never be exposed publicly. Accounts
live under ``<runtime>/oidc/users.json`` as scrypt hashes. Passwords are typed by the
person running the Workbench (``sandbox add-user``) and never printed or written in
clear, so a terminal recording of ``sandbox serve`` shows no secret.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from enterprise_sandbox import oidc
from enterprise_sandbox.services.apps import gateway_app, rest_app, soap_app
from enterprise_sandbox.services.faults import Faults
from enterprise_sandbox.services.feed import write_drop
from enterprise_sandbox.workbench.app import create_app as workbench_app
from enterprise_sandbox.workbench.seed import (
    FIXTURE_ACTOR,
    cards_by_kind,
    context_for,
    synthetic_case,
)
from enterprise_sandbox.workbench.store import Workbench
from enterprise_sandbox.world import build_world
from recordkit.artifacts import ArtifactStore
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records

PORTS = {"workbench": 8080, "oidc": 8090, "gateway": 8091, "rest": 8092, "soap": 8093}
SEED_KINDS = ("serious_injury", "five_day", "user_error", "ambiguous", "death")
ROLES = {"reviewer": ["reviewer"], "approver": ["approver"]}


def add_user(
    users: Path, sub: str, name: str, role: str, password: str, scripted: bool = False
) -> None:
    """Add or replace one account; only the scrypt hash is stored."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {sorted(ROLES)}")
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")
    data: dict[str, Any] = {}
    if users.exists():
        data = {k: vars(v) for k, v in oidc.load_accounts(users).items()}
    data[sub] = {
        "sub": sub,
        "name": name,
        "roles": ROLES[role],
        "password": oidc.hash_password(password),
        "scripted": scripted,
    }
    users.parent.mkdir(parents=True, exist_ok=True)
    tmp = users.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.chmod(tmp, 0o600)
    tmp.replace(users)


def seed_cases(wb: Workbench, kinds: tuple[str, ...] = SEED_KINDS) -> int:
    """Seed one synthetic case per kind into an empty database; returns how many."""
    row = wb.records.conn.execute("SELECT count(*) FROM record WHERE kind = 'case'").fetchone()
    if row and row[0]:
        return 0
    by_kind = cards_by_kind()
    for kind in kinds:
        card = by_kind[kind][0]
        case, transcript = synthetic_case(card)
        wb.create(case, transcript, None, context_for(card), FIXTURE_ACTOR)
    return len(kinds)


@dataclass
class Stack:
    urls: dict[str, str]
    seeded_cases: int
    servers: dict[str, uvicorn.Server] = field(repr=False)
    conn: Any = field(repr=False)

    def stop(self) -> None:
        for s in self.servers.values():
            s.should_exit = True
        self.conn.close()


def _run(app: Any, host: str, port: int) -> uvicorn.Server:
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    return server


def start(
    dsn: str,
    runtime: Path,
    *,
    host: str = "127.0.0.1",
    public_host: str | None = None,
    seed: int = 7,
    ports: dict[str, int] | None = None,
) -> Stack:
    """Start every service in this process; ``public_host`` is the name browsers use."""
    users = runtime / "oidc" / "users.json"
    if not users.exists():
        raise SystemExit(f"no accounts yet: run `sandbox add-user` first ({users})")
    runtime.mkdir(parents=True, exist_ok=True)
    ports = {**PORTS, **(ports or {})}
    world = build_world(seed=seed)
    write_drop(world, runtime / "drop")
    seen = public_host or host
    issuer = f"http://{seen}:{ports['oidc']}"
    redirect = f"http://{seen}:{ports['workbench']}/callback"
    provider = oidc.Provider(
        issuer,
        oidc.load_accounts(users),
        runtime / "oidc" / "audit.jsonl",
        clients={"workbench": [redirect]},
    )
    with connect(dsn) as admin:
        migrate(admin)
    conn = connect(dsn, autocommit=True)
    use_app_role(conn)
    records = Records(conn)
    records.ensure_actor(FIXTURE_ACTOR, "system", "Fixture extraction from synthetic gold")
    wb = Workbench(records, ArtifactStore(runtime / "artifacts"))
    seeded = seed_cases(wb)
    # The intake API is on only when the caller hands over a token through the environment;
    # only its hash is kept.
    token = os.environ.get("WORKBENCH_INTAKE_TOKEN")
    intake_hash = hashlib.sha256(token.encode()).hexdigest() if token else None
    # Server-side calls go to the loopback ports even when browsers use another host name.
    token_url = f"http://127.0.0.1:{ports['oidc']}/token"
    gateway_url = f"http://127.0.0.1:{ports['gateway']}/emdr"

    def exchange(code: str, verifier: str) -> dict[str, Any]:
        r = httpx.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect,
                "client_id": "workbench",
                "code_verifier": verifier,
            },
            timeout=30,
        )
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        return data

    def send(xml: bytes) -> tuple[int, bytes]:
        r = httpx.post(gateway_url, content=xml, timeout=30)
        return r.status_code, r.content

    apps = {
        "oidc": oidc.create_app(provider),
        "gateway": gateway_app(),
        "rest": rest_app(world, Faults(seed=seed, rate_limit=5)),
        "soap": soap_app(world, drift_after=20),
        "workbench": workbench_app(
            wb,
            issuer=issuer,
            client_id="workbench",
            redirect_uri=redirect,
            public_pem=provider.public_pem(),
            exchange=exchange,
            send=send,
            intake_token_sha256=intake_hash,
        ),
    }
    servers = {name: _run(app, host, ports[name]) for name, app in apps.items()}
    deadline = time.monotonic() + 15
    while not all(s.started for s in servers.values()):
        if time.monotonic() > deadline:
            raise RuntimeError("services did not start within 15 s (ports busy?)")
        time.sleep(0.1)
    urls = {k: f"http://{seen}:{p}" for k, p in ports.items()}
    return Stack(urls=urls, seeded_cases=seeded, servers=servers, conn=conn)
