# ruff: noqa: E501  (inline HTML templates read better unwrapped)
"""Quality Workbench web app: server-rendered pages behind the sandbox OIDC provider.

Reviewers see each field beside its highlighted transcript evidence, with audio playback
at the quoted timestamp, the rule path and deadline, the audio hash, the audit trail with
AI, system and human entries, and the signature state. Local use only; never exposed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import secrets
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from itsdangerous import BadSignature, URLSafeSerializer

from enterprise_sandbox.oidc import pkce_pair, verify_id_token
from enterprise_sandbox.workbench.store import User, Workbench, WorkbenchError, case_from
from mdrkit.case import fact_specs, get_fact
from mdrkit.transcript import Transcript

CSS = (
    "body{font-family:sans-serif;margin:1.5rem;max-width:1100px}td,th{border:1px solid #ccc;"
    "padding:.3rem .5rem;vertical-align:top}table{border-collapse:collapse}mark{background:#ffe08a}"
    ".grounded{color:#065f46}.unsupported{color:#9b1c1c}.banner{background:#eef;padding:.5rem}"
)
BANNER = (
    "<p class='banner'>Demonstration only: not a medical device; nothing is sent to the "
    "FDA. The eMDR gateway is a local mock. All cases here are synthetic.</p>"
)


def page(title: str, body: str) -> str:
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
        f"<style>{CSS}</style></head><body>{BANNER}<h1>{html.escape(title)}</h1>{body}</body></html>"
    )


def highlight(text: str, quote: str) -> str:
    i = text.lower().find(quote.lower().rstrip("."))
    if not quote or i < 0:
        return html.escape(text)
    j = i + len(quote.rstrip("."))
    return (
        html.escape(text[:i])
        + "<mark>"
        + html.escape(text[i:j])
        + "</mark>"
        + html.escape(text[j:])
    )


def create_app(
    wb: Workbench,
    *,
    issuer: str,
    client_id: str,
    redirect_uri: str,
    public_pem: bytes,
    exchange: Callable[[str, str], dict[str, Any]],
    send: Callable[[bytes], tuple[int, bytes]],
    secret: str | None = None,
    intake_token_sha256: str | None = None,
) -> FastAPI:
    app = FastAPI(title="Quality Workbench (local)")
    signer = URLSafeSerializer(secret or secrets.token_urlsafe(32), salt="workbench")

    def session(request: Request) -> dict[str, Any]:
        raw = request.cookies.get("wb")
        if not raw:
            return {}
        try:
            data: dict[str, Any] = signer.loads(raw)
        except BadSignature:
            return {}
        return data

    def user_of(request: Request) -> User:
        s = session(request)
        if "sub" not in s:
            raise HTTPException(401, "sign in first: /login")
        return User(s["sub"], s["name"], s["roles"], s["auth_time"], s.get("scripted", False))

    def with_session(resp: Response, data: dict[str, Any]) -> Response:
        resp.set_cookie("wb", signer.dumps(data), httponly=True, samesite="strict")
        return resp

    @app.get("/login")
    def login(request: Request, next: str = "/cases") -> Response:
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(16)
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "nonce": secrets.token_urlsafe(8),
            "prompt": "login",
            "max_age": "0",
        }
        resp = RedirectResponse(f"{issuer}/authorize?{urlencode(params)}", status_code=303)
        return with_session(
            resp, {**session(request), "pkce": verifier, "state": state, "next": next}
        )

    @app.get("/callback")
    def callback(request: Request, code: str, state: str) -> Response:
        s = session(request)
        if state != s.get("state"):
            raise HTTPException(400, "state mismatch")
        tokens = exchange(code, s["pkce"])
        claims = verify_id_token(tokens["id_token"], public_pem, issuer, client_id)
        data = {
            "sub": claims["sub"],
            "name": claims["name"],
            "roles": claims["roles"],
            "auth_time": claims["auth_time"],
            "scripted": claims.get("scripted", False),
        }
        return with_session(RedirectResponse(s.get("next", "/cases"), status_code=303), data)

    @app.get("/cases", response_class=HTMLResponse)
    def cases(request: Request) -> str:
        user_of(request)
        rows = wb.records.conn.execute(
            "SELECT record_id FROM record WHERE kind = 'case' ORDER BY created_at"
        ).fetchall()
        items = []
        for (rid,) in rows:
            version, content = wb.current(rid)
            case = case_from(content)
            st = wb.records.signature_state(rid)
            cat = case.triage.category if case.triage else "-"
            items.append(
                f"<tr><td><a href='/cases/{rid}'>{rid}</a></td><td>{cat}</td>"
                f"<td>v{version}</td><td>{'signed' if st['exportable'] else 'unsigned'}</td></tr>"
            )
        return page(
            "Cases",
            "<table><tr><th>Case</th><th>Triage (rule-derived)</th><th>Version</th>"
            "<th>Signature</th></tr>" + "".join(items) + "</table>",
        )

    @app.get("/cases/{rid}", response_class=HTMLResponse)
    def case_page(request: Request, rid: uuid.UUID) -> str:
        user = user_of(request)
        version, content = wb.current(rid)
        case = case_from(content)
        tx = Transcript.model_validate(content["transcript"])
        utts = tx.by_id()
        audio = content.get("audio_sha256")
        rows = []
        for spec in fact_specs().values():
            g = get_fact(case, spec.path)
            ev = g.evidence[0] if g.evidence else None
            quote = ""
            if ev and ev.utterance_id in utts:
                quote = (
                    f"{highlight(utts[ev.utterance_id].text, ev.quote)} "
                    f"<small>({ev.utterance_id}, {ev.start_ms}-{ev.end_ms} ms)</small>"
                )
                if audio:
                    quote += (
                        f" <audio controls preload='none' src='/cases/{rid}/audio#t="
                        f"{ev.start_ms / 1000:.2f},{ev.end_ms / 1000:.2f}'></audio>"
                    )
            value = "" if g.value is None else html.escape(str(g.value))
            rows.append(
                f"<tr><td>{spec.form_item}</td><td>{html.escape(spec.label)}</td>"
                f"<td class='{g.status}'>{value} <small>{g.status}, {g.source}</small></td>"
                f"<td>{quote}</td><td><form method='post' action='/cases/{rid}/fields/{spec.path}'>"
                "<input name='value' size='10'><input name='reason' placeholder='reason' size='14'>"
                "<button name='action' value='confirm'>Confirm</button>"
                "<button name='action' value='edit'>Edit</button></form></td></tr>"
            )
        tri = case.triage
        rule_path = "".join(
            f"<li>{html.escape(h.rule_id)}: {html.escape(h.finding)} "
            f"<small>{html.escape(h.citation)}</small></li>"
            for h in (tri.rule_path if tri else [])
        )
        trail = "".join(
            f"<tr><td>{e['seq']}</td><td>{e['at']:%Y-%m-%d %H:%M:%S}Z</td><td>{e['actor_type']}</td>"
            f"<td>{html.escape(e['actor_id'])}</td><td>{e['action']}</td>"
            f"<td>{html.escape(e['field_path'] or '')}</td><td>{html.escape(e['reason'] or '')}</td></tr>"
            for e in wb.records.audit_trail(rid)
        )
        st = wb.records.signature_state(rid)
        body = (
            f"<p>Signed in as {html.escape(user.name)} ({', '.join(user.roles)}). Version {version}. "
            f"Audio SHA-256: <code>{audio or 'none'}</code>.</p>"
            f"<h2>Triage (rule-derived)</h2><p><b>{tri.category if tri else '-'}</b>, deadline "
            f"{tri.deadline_utc if tri and tri.deadline_utc else 'none'}; engine {tri.engine_version if tri else ''}"
            f"</p><ul>{rule_path}</ul>"
            f"<form method='post' action='/cases/{rid}/lower'><select name='category'>"
            "<option>thirty_day</option><option>not_reportable</option></select>"
            "<input name='rationale' placeholder='written rationale' size='40'>"
            "<button>Lower outcome (needs a second signature)</button></form>"
            "<h2>Fields</h2><table><tr><th>3500A</th><th>Field</th><th>Value</th><th>Evidence</th>"
            f"<th>Review</th></tr>{''.join(rows)}</table>"
            f"<h2>Signatures</h2><p>{len(st['approvals'])} of {st['required']} approvals on this "
            f"version.</p><form method='post' action='/cases/{rid}/sign'><button name='meaning' "
            "value='approval'>Sign (approval)</button><button name='meaning' value='review'>Sign (review)"
            f"</button></form><form method='post' action='/cases/{rid}/export'><button>Export to the "
            "local eMDR mock</button></form>"
            "<h2>Audit trail</h2><table><tr><th>#</th><th>Time (UTC)</th><th>Actor type</th><th>Actor</th>"
            f"<th>Action</th><th>Field</th><th>Reason</th></tr>{trail}</table>"
        )
        return page(f"Case {rid}", body)

    @app.get("/cases/{rid}/audio")
    def audio(request: Request, rid: uuid.UUID) -> Response:
        user_of(request)
        _, content = wb.current(rid)
        sha = content.get("audio_sha256")
        if not sha:
            raise HTTPException(404, "no audio")
        return Response(wb.artifacts.get(sha), media_type="audio/wav")

    def back(rid: uuid.UUID) -> RedirectResponse:
        return RedirectResponse(f"/cases/{rid}", status_code=303)

    @app.post("/cases/{rid}/fields/{path}")
    def field(
        request: Request,
        rid: uuid.UUID,
        path: str,
        action: str = Form(),
        value: str = Form(""),
        reason: str = Form(""),
    ) -> Response:
        user = user_of(request)
        try:
            parsed: Any = json.loads(value) if value.strip() in {"true", "false"} else value
            wb.update_fact(
                rid, user, path, value=parsed, confirm=action == "confirm", reason=reason
            )
        except WorkbenchError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(rid)

    @app.post("/cases/{rid}/lower")
    def lower(
        request: Request, rid: uuid.UUID, category: str = Form(), rationale: str = Form("")
    ) -> Response:
        user = user_of(request)
        try:
            wb.lower_triage(rid, user, category, rationale)
        except WorkbenchError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(rid)

    @app.post("/cases/{rid}/sign")
    def sign(request: Request, rid: uuid.UUID, meaning: str = Form()) -> Response:
        user = user_of(request)
        try:
            wb.sign(rid, user, meaning)
        except WorkbenchError as exc:
            if "re-authenticate" in str(exc):
                return RedirectResponse(
                    f"/login?{urlencode({'next': f'/cases/{rid}'})}", status_code=303
                )
            raise HTTPException(403, str(exc)) from exc
        return back(rid)

    @app.post("/api/intake")
    def intake(request: Request, body: dict[str, Any]) -> Response:
        """Create a case from the intake pipeline: a service call, not a reviewer action.

        Enabled only when the server was started with an intake token; the token is
        compared by SHA-256. The case enters as an unsigned version from the intake
        system actor; a person still has to review and sign it.
        """
        if intake_token_sha256 is None:
            raise HTTPException(404, "intake API not enabled")
        auth = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        digest = hashlib.sha256(auth.encode()).hexdigest()
        if not auth or not hmac.compare_digest(digest, intake_token_sha256):
            raise HTTPException(401, "bad intake token")
        try:
            case = case_from({"case": body["case"]})
            transcript = Transcript.model_validate(body["transcript"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(400, f"bad intake payload: {exc}") from exc
        audio = base64.b64decode(body["audio_b64"]) if body.get("audio_b64") else None
        rid = wb.create(
            case,
            transcript,
            audio,
            dict(body.get("context") or {}),
            "system:intake",
            prompt_sha256=body.get("prompt_sha256"),
        )
        _, content = wb.current(rid)
        return Response(
            json.dumps({"record_id": str(rid), "triage": content["case"]["triage"]}),
            media_type="application/json",
        )

    @app.post("/cases/{rid}/export")
    def export(request: Request, rid: uuid.UUID) -> Response:
        user = user_of(request)
        try:
            result = wb.export(rid, user, send)
        except WorkbenchError as exc:
            raise HTTPException(409, str(exc)) from exc
        return Response(json.dumps(result), media_type="application/json")

    return app
