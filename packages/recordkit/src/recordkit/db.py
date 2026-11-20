"""Connections and schema migrations for the records database (PostgreSQL)."""

from __future__ import annotations

import hashlib
import os
from importlib import resources

import psycopg

APP_ROLE = "recordkit_app"


def connect(dsn: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    dsn = dsn or os.environ.get("RECORDKIT_DSN")
    if not dsn:
        raise RuntimeError("set RECORDKIT_DSN or pass a DSN")
    return psycopg.connect(dsn, autocommit=autocommit)


def migrations() -> list[tuple[str, str]]:
    folder = resources.files("recordkit.migrations")
    names = sorted(p.name for p in folder.iterdir() if p.name.endswith(".sql"))
    return [(n, folder.joinpath(n).read_text()) for n in names]


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply pending migrations in order; refuse if an applied file has changed."""
    applied_now = []
    with conn.transaction():
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name text PRIMARY KEY, sha256 char(64) NOT NULL,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        rows = conn.execute("SELECT name, sha256 FROM schema_migrations").fetchall()
        done: dict[str, str] = {str(n): str(h) for n, h in rows}
        for name, sql in migrations():
            digest = hashlib.sha256(sql.encode()).hexdigest()
            if name in done:
                if done[name] != digest:
                    raise RuntimeError(f"migration {name} changed after it was applied")
                continue
            conn.execute(sql.encode())  # migration files are trusted SQL from this package
            conn.execute(
                "INSERT INTO schema_migrations (name, sha256) VALUES (%s, %s)", (name, digest)
            )
            applied_now.append(name)
    return applied_now


def use_app_role(conn: psycopg.Connection) -> None:
    """Drop to the append-only application role for the rest of the session."""
    conn.execute(f"SET ROLE {APP_ROLE}")
