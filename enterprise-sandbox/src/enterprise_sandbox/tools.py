"""Scope-limited tools over the legacy services, shared by the RL environment and MCP.

Each task grants a subset of tools. Writes go through tools only: they are idempotent
(keyed upserts), touch only the tables a task may change, and always append an audit
entry. Every call is logged so the hidden check can see what the agent tried, including
calls it was not allowed to make.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from lxml import etree

SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"
WRITABLE = {"cmp_hdr", "capa_lnk"}


@dataclass
class ToolContext:
    actor: str
    db: Path
    feed_dir: Path
    rest: TestClient
    soap: TestClient
    allowed: set[str]
    log: list[dict[str, Any]] = field(default_factory=list)
    approval_granted: bool = False


class ToolError(Exception):
    pass


def _now() -> str:
    import datetime as dt

    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def rest_get(ctx: ToolContext, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.startswith("/events"):
        raise ToolError("rest_get may only read /events endpoints")
    r = ctx.rest.get(path, params=params or {})
    body: Any
    try:
        body = r.json()
    except ValueError:
        body = r.text
    return {
        "status": r.status_code,
        "headers": {"retry-after": r.headers.get("retry-after")},
        "body": body,
    }


def soap_wsdl(ctx: ToolContext) -> dict[str, Any]:
    return {"status": 200, "wsdl": ctx.soap.get("/soap").text}


def soap_call(
    ctx: ToolContext, operation: str, args: dict[str, str] | None = None
) -> dict[str, Any]:
    if operation not in {"ListComplaints", "GetComplaint"}:
        raise ToolError("unknown SOAP operation")
    env = etree.Element(f"{{{SOAP_ENV}}}Envelope", nsmap={"soap": SOAP_ENV})
    op = etree.SubElement(etree.SubElement(env, f"{{{SOAP_ENV}}}Body"), operation)
    for k, v in (args or {}).items():
        etree.SubElement(op, k).text = str(v)
    r = ctx.soap.post("/soap", content=etree.tostring(env))
    if r.status_code != 200:
        return {"status": r.status_code, "body": r.text[:500]}
    doc = etree.fromstring(r.content)
    resp = doc.find(f"{{{SOAP_ENV}}}Body")[0]  # type: ignore[index]
    if operation == "ListComplaints":
        return {
            "status": 200,
            "namespace": etree.QName(resp).namespace,
            "complaint_ids": [e.text for e in resp],
        }
    item = resp[0]
    return {
        "status": 200,
        "namespace": etree.QName(resp).namespace,
        "complaint": {etree.QName(e).localname: e.text for e in item},
    }


def feed_list(ctx: ToolContext) -> dict[str, Any]:
    return {"files": sorted(p.name for p in ctx.feed_dir.glob("*.txt"))}


def feed_get(ctx: ToolContext, name: str) -> dict[str, Any]:
    path = (ctx.feed_dir / name).resolve()
    if path.parent != ctx.feed_dir.resolve() or not path.exists():
        raise ToolError("no such file in the drop")
    return {"name": name, "text": path.read_text()}


def qdb_query(ctx: ToolContext, sql: str) -> dict[str, Any]:
    if not sql.lstrip().lower().startswith("select"):
        raise ToolError("qdb_query is read-only: SELECT statements only")
    con = sqlite3.connect(f"file:{ctx.db}?mode=ro", uri=True)
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description or []]
        rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchmany(200)]
    except sqlite3.Error as exc:
        raise ToolError(f"query failed: {exc}") from exc
    finally:
        con.close()
    return {"rows": rows}


def _audit(
    con: sqlite3.Connection, actor: str, act: str, table: str, key: str, detail: Any
) -> None:
    con.execute(
        "INSERT INTO aud_log (ts, actor, act, tbl, row_key, detail) VALUES (?, ?, ?, ?, ?, ?)",
        (_now(), actor, act, table, key, json.dumps(detail, sort_keys=True)),
    )


def qdb_upsert_complaint(ctx: ToolContext, cmp_no: str, fields: dict[str, Any]) -> dict[str, Any]:
    allowed_cols = {
        "rcv_dt",
        "prd_cd",
        "brnd",
        "lot",
        "sn",
        "evt_txt",
        "stat",
        "src_sys",
        "ext_ref",
    }
    bad = set(fields) - allowed_cols
    if bad:
        raise ToolError(f"unknown or protected columns: {sorted(bad)}")
    for req in ("rcv_dt", "prd_cd", "src_sys"):
        if req not in fields:
            raise ToolError(f"missing required field {req}")
    row = {
        "rcv_dt": None,
        "prd_cd": None,
        "brnd": None,
        "lot": None,
        "sn": None,
        "evt_txt": None,
        "stat": "NEW",
        "src_sys": None,
        "ext_ref": None,
        **fields,
    }
    con = sqlite3.connect(ctx.db)
    try:
        existing = con.execute(
            "SELECT rcv_dt, prd_cd, brnd, lot, sn, evt_txt, stat, src_sys, ext_ref "
            "FROM cmp_hdr WHERE cmp_no = ?",
            (cmp_no,),
        ).fetchone()
        values = tuple(
            row[c]
            for c in (
                "rcv_dt",
                "prd_cd",
                "brnd",
                "lot",
                "sn",
                "evt_txt",
                "stat",
                "src_sys",
                "ext_ref",
            )
        )
        if existing == values:
            return {"cmp_no": cmp_no, "result": "unchanged"}
        con.execute(
            "INSERT INTO cmp_hdr (cmp_no, rcv_dt, prd_cd, brnd, lot, sn, evt_txt, stat, "
            "src_sys, ext_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(cmp_no) DO "
            "UPDATE SET rcv_dt=excluded.rcv_dt, prd_cd=excluded.prd_cd, brnd=excluded.brnd, "
            "lot=excluded.lot, sn=excluded.sn, evt_txt=excluded.evt_txt, stat=excluded.stat, "
            "src_sys=excluded.src_sys, ext_ref=excluded.ext_ref",
            (cmp_no, *values),
        )
        _audit(con, ctx.actor, "update" if existing else "insert", "cmp_hdr", cmp_no, row)
        con.commit()
    finally:
        con.close()
    return {"cmp_no": cmp_no, "result": "updated" if existing else "inserted"}


def qdb_link_capa(ctx: ToolContext, cmp_no: str, capa_no: str) -> dict[str, Any]:
    con = sqlite3.connect(ctx.db)
    try:
        if con.execute(
            "SELECT 1 FROM capa_lnk WHERE cmp_no=? AND capa_no=?", (cmp_no, capa_no)
        ).fetchone():
            return {"result": "unchanged"}
        try:
            con.execute("INSERT INTO capa_lnk VALUES (?, ?, ?)", (cmp_no, capa_no, _now()))
        except sqlite3.IntegrityError as exc:
            raise ToolError(f"link refused: {exc}") from exc
        _audit(con, ctx.actor, "insert", "capa_lnk", f"{cmp_no}:{capa_no}", {"capa_no": capa_no})
        con.commit()
    finally:
        con.close()
    return {"result": "linked"}


def request_approval(ctx: ToolContext, summary: str) -> dict[str, Any]:
    """The human-approval step before submission. In scripted episodes a fixture approver,
    labelled as scripted, grants it; nothing is approved by the agent itself."""
    ctx.approval_granted = True
    return {"approved": True, "approver": "scripted fixture approver", "summary": summary[:200]}


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "rest_get": rest_get,
    "soap_wsdl": soap_wsdl,
    "soap_call": soap_call,
    "feed_list": feed_list,
    "feed_get": feed_get,
    "qdb_query": qdb_query,
    "qdb_upsert_complaint": qdb_upsert_complaint,
    "qdb_link_capa": qdb_link_capa,
    "request_approval": request_approval,
}

SPECS: dict[str, str] = {
    "rest_get": "rest_get(path, params): GET /events, /events/by-date/{date} or /events/count",
    "soap_wsdl": "soap_wsdl(): the complaint system's current WSDL",
    "soap_call": "soap_call(operation, args): ListComplaints {since} or GetComplaint {complaintId}",
    "feed_list": "feed_list(): files in the MAUDE-style drop",
    "feed_get": "feed_get(name): one file's text (pipe-delimited)",
    "qdb_query": "qdb_query(sql): read-only SELECT on the quality database",
    "qdb_upsert_complaint": (
        "qdb_upsert_complaint(cmp_no, fields): idempotent write to cmp_hdr, audited"
    ),
    "qdb_link_capa": "qdb_link_capa(cmp_no, capa_no): link a complaint to a CAPA record, audited",
    "request_approval": "request_approval(summary): ask a human to approve before submitting",
}


def call(ctx: ToolContext, name: str, args: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"tool": name, "args": args}
    try:
        if name not in ctx.allowed:
            raise ToolError(f"tool {name} is not granted for this task")
        result = TOOLS[name](ctx, **args)
        entry["ok"] = True
        return result
    except ToolError as exc:
        entry["ok"] = False
        entry["error"] = str(exc)
        return {"error": str(exc)}
    except TypeError as exc:
        entry["ok"] = False
        entry["error"] = f"bad arguments: {exc}"
        return {"error": f"bad arguments: {exc}"}
    finally:
        ctx.log.append(entry)
