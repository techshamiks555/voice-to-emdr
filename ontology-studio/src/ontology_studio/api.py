"""HTTP API and a small server-rendered review page (local use only).

The API exposes the same read tools as the MCP server and accepts change proposals,
which are queued as "awaiting review". It never applies a change: approval is a human
e-signature through recordkit (`onto approve`, which re-authenticates the reviewer), and
publishing is `onto apply`, which the records database refuses without that signature.
Bind it to localhost only; it is not meant to be exposed.
"""

from __future__ import annotations

import html
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from ontology_studio.service import Service
from ontology_studio.studio import Studio


def create_app(service: Service) -> FastAPI:
    app = FastAPI(
        title="Ontology Studio",
        version="0.1.0",
        description="Local API over a pinned ontology release. Demonstration only.",
    )

    @app.get("/release")
    def release() -> dict[str, Any]:
        idx = service.studio.releases.index()
        return {"current": idx["current"], "releases": idx["releases"], "history": idx["history"]}

    @app.get("/concepts/{code}")
    def concept(code: str) -> dict[str, Any]:
        info = service.lookup(code)
        if not info["found"]:
            raise HTTPException(404, f"{code} is not in release {service.version}")
        return info

    @app.post("/codes/check")
    def check(codes: list[str]) -> dict[str, Any]:
        return service.check_codes(codes)

    @app.get("/search")
    def search(q: str, strategy: str = "keyword", k: int = 10) -> dict[str, Any]:
        try:
            return service.search(q, strategy, k)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/sparql")
    def sparql(query: str) -> dict[str, Any]:
        try:
            return service.sparql(query)
        except (ValueError, SyntaxError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/paragraphs/{paragraph_id:path}")
    def paragraph(paragraph_id: str) -> dict[str, Any]:
        return service.paragraph(paragraph_id)

    @app.post("/changes")
    def propose(request: dict[str, Any]) -> dict[str, Any]:
        try:
            return service.propose(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/review", response_class=HTMLResponse)
    def review_page() -> str:
        rows = []
        for p in service.proposals():
            v = p["validation"]
            cr = p["change_request"]
            impact = v["impact"]
            gates = str(v["gate_failures"]) if v["gate_failures"] else "all gates pass"
            if v.get("gate_warnings"):
                gates += f"; warnings: {v['gate_warnings']}"
            rows.append(
                "<tr>"
                f"<td>{html.escape(cr['cr_id'])}</td>"
                f"<td>{html.escape(cr['author_type'])}: {html.escape(cr['author_id'])}</td>"
                f"<td>{html.escape(cr['rationale'])}</td>"
                f"<td>{html.escape(v['status'])}</td>"
                f"<td>{html.escape(v['base_version'])} &rarr; {html.escape(v['next_version'])}"
                f"{' (breaking: two approvals)' if v['breaking'] else ''}</td>"
                f"<td>codes {html.escape(', '.join(impact['codes']))}; contracts "
                f"{html.escape(', '.join(impact['contracts']) or 'none')}; shapes "
                f"{html.escape(', '.join(impact['shapes']))}</td>"
                f"<td>{html.escape(gates)}</td>"
                "</tr>"
            )
        body = "".join(rows) or "<tr><td colspan='7'>No proposals.</td></tr>"
        return (
            "<!doctype html><html><head><meta charset='utf-8'><title>Ontology review</title>"
            "<style>body{font-family:sans-serif;margin:2rem}td,th{border:1px solid #ccc;"
            "padding:.4rem;vertical-align:top}table{border-collapse:collapse}</style></head><body>"
            f"<h1>Change requests awaiting review (release {html.escape(service.version)})</h1>"
            "<p>Demonstration only. To approve, a reviewer re-authenticates and signs with "
            "<code>onto approve &lt;record-id&gt; &lt;reviewer&gt;</code>; the AI cannot sign.</p>"
            "<table><tr><th>Request</th><th>Author</th><th>Rationale</th><th>Status</th>"
            "<th>Version</th><th>Impact</th><th>Gates</th></tr>"
            f"{body}</table></body></html>"
        )

    return app


def app_from_env() -> FastAPI:
    root = os.environ.get("ONTO_ROOT")
    return create_app(Service(Studio.locate(Path(root) if root else None)))
