"""Local load test of the served sandbox: Workbench pages, sign-in and the fault-injected REST.

Targets only services this process starts on 127.0.0.1, against a throwaway PostgreSQL
container. The account is a fixture labelled as scripted with a password generated in
memory for the run. Every latency is stored with the HTTP status, so each latency row
sits beside its success share.
"""

from __future__ import annotations

import json
import secrets
import socket
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from enterprise_sandbox.serve import Stack, add_user, start
from recordkit.testing import IMAGE as POSTGRES_IMAGE
from recordkit.testing import throwaway_postgres

SCENARIOS = ("workbench_case_page", "oidc_sign_in", "rest_events_faulted")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def sign_in(stack: Stack, user: str, password: str) -> httpx.Client:
    wb = httpx.Client(base_url=stack.urls["workbench"], timeout=30)
    r = wb.get("/login", follow_redirects=False)
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    form = {k: q[k] for k in ("client_id", "redirect_uri", "state", "code_challenge", "nonce")}
    r = httpx.post(
        f"{stack.urls['oidc']}/authorize",
        data={**form, "username": user, "password": password},
        follow_redirects=False,
        timeout=30,
    )
    if r.status_code != 303:
        raise RuntimeError(f"sign-in refused: {r.status_code}")
    cb = urlparse(r.headers["location"])
    r = wb.get(f"/callback?{cb.query}", follow_redirects=False)
    if r.status_code != 303:
        raise RuntimeError(f"sign-in failed: {r.status_code}")
    return wb


def _timed(fn: Any) -> tuple[float, int]:
    t0 = time.perf_counter()
    status = fn()
    return (time.perf_counter() - t0) * 1000.0, status


def run_load(
    out: Path, *, runs: int = 5, requests: int = 100, concurrency: tuple[int, ...] = (1, 8)
) -> list[dict[str, Any]]:
    """Run every scenario ``runs`` times and append one row per request to ``out``."""
    password = secrets.token_urlsafe(18)
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        runtime = Path(tmp)
        add_user(
            runtime / "oidc" / "users.json",
            "reviewer-scripted",
            "Scripted Reviewer (fixture)",
            "reviewer",
            password,
            scripted=True,
        )
        ports = {k: _free_port() for k in ("workbench", "oidc", "gateway", "rest", "soap")}
        with throwaway_postgres() as dsn:
            stack = start(dsn, runtime, ports=ports)
            try:
                wb = sign_in(stack, "reviewer-scripted", password)
                page = wb.get("/cases").text
                rid = page.split("/cases/")[1].split('"')[0].split("'")[0]
                cookies = dict(wb.cookies)
                rest = stack.urls["rest"]

                def case_page() -> int:
                    with httpx.Client(cookies=cookies, timeout=30) as c:
                        return c.get(f"{stack.urls['workbench']}/cases/{rid}").status_code

                def oidc_login() -> int:
                    sign_in(stack, "reviewer-scripted", password).close()
                    return 200

                def rest_events() -> int:
                    return httpx.get(f"{rest}/events/count", timeout=30).status_code

                plans = [("workbench_case_page", case_page, c) for c in concurrency]
                plans += [("oidc_sign_in", oidc_login, 1), ("rest_events_faulted", rest_events, 1)]
                for scenario, fn, conc in plans:
                    n = requests if scenario != "oidc_sign_in" else max(10, requests // 5)
                    for run in range(runs):
                        with ThreadPoolExecutor(max_workers=conc) as pool:
                            results = list(pool.map(_timed, [fn] * n))
                        for i, (ms, status) in enumerate(results):
                            rows.append(
                                {
                                    "scenario": scenario,
                                    "concurrency": conc,
                                    "run": run,
                                    "i": i,
                                    "ms": round(ms, 4),
                                    "status": status,
                                }
                            )
            finally:
                stack.stop()
    with out.open("a") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    return rows


def engine_versions() -> str:
    names = ("uvicorn", "fastapi", "httpx", "psycopg")
    parts = [f"{n} {metadata.version(n)}" for n in names]
    pg = POSTGRES_IMAGE.split("@")[0].rsplit("/", 1)[-1]
    return ", ".join(parts) + f"; PostgreSQL container {pg} pinned by digest"
