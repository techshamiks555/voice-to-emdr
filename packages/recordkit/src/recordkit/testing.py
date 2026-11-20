"""Throwaway PostgreSQL databases for tests, demos and `make audit-verify`.

Uses ``RECORDKIT_TEST_DSN`` when set (a server where a fresh database is created and
dropped afterwards); otherwise starts a disposable container from an image pinned by
digest with podman or docker, bound to localhost only, with a password generated for
that run and never written to disk.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import sql

# PostgreSQL 16.15 (alpine), OCI image index digest checked on 2026-11-20.
IMAGE = (
    "docker.io/library/postgres:16-alpine"
    "@sha256:0cefaabd882e42bcb2a2f3dc56d3ce4770560ba62fd7f197f1a2e008fd5731ab"
)


def _runtime() -> str:
    for name in ("podman", "docker"):
        if shutil.which(name):
            return name
    raise RuntimeError("no container runtime (podman or docker) and RECORDKIT_TEST_DSN unset")


def _wait(dsn: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            with psycopg.connect(dsn, connect_timeout=2) as c:
                c.execute("SELECT 1")
            return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


@contextmanager
def throwaway_postgres() -> Iterator[str]:
    base = os.environ.get("RECORDKIT_TEST_DSN")
    if base:
        name = f"recordkit_test_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(base, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        info = psycopg.conninfo.conninfo_to_dict(base)
        info["dbname"] = name
        try:
            yield psycopg.conninfo.make_conninfo(**info)  # type: ignore[arg-type]
        finally:
            with psycopg.connect(base, autocommit=True) as admin:
                admin.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
                )
        return
    runtime = _runtime()
    password = secrets.token_urlsafe(24)
    name = f"recordkit-{uuid.uuid4().hex[:10]}"
    subprocess.run(
        [
            runtime,
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "-e",
            f"POSTGRES_PASSWORD={password}",
            "-p",
            "127.0.0.1::5432",
            IMAGE,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        port_line = (
            subprocess.run(
                [runtime, "port", name, "5432"], check=True, capture_output=True, text=True
            )
            .stdout.strip()
            .splitlines()[0]
        )
        port = port_line.rsplit(":", 1)[1]
        dsn = psycopg.conninfo.make_conninfo(
            host="127.0.0.1", port=port, user="postgres", password=password, dbname="postgres"
        )
        _wait(dsn)
        yield dsn
    finally:
        subprocess.run([runtime, "rm", "-f", name], capture_output=True, check=False)
