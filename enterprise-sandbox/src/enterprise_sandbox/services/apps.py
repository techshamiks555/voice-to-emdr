"""The legacy services as FastAPI apps: REST events, SOAP complaints, the eMDR gateway mock.

- REST (`/events`): a rate-limited API over synthetic device events with cursor pagination
  that is broken on purpose: the cursor carries only the last date, so a page boundary
  inside one date skips the rest of that date. `/events/by-date/{date}` and `/events/count`
  let a careful client find and fill the gap.
- SOAP (`/soap`): a complaint system with `ListComplaints` and `GetComplaint`. After a
  configurable number of requests its WSDL drifts: the namespace version changes and
  `lotNo`/`serialNo` become `lotNumber`/`serial`.
- eMDR gateway mock (`/emdr`): validates the eMDR-like XML subset and returns an
  acknowledgement. It never forwards anything anywhere.
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from lxml import etree

from enterprise_sandbox.services.faults import Faults
from enterprise_sandbox.world import World
from mdrkit.emdr import validate


def _apply_faults(faults: Faults) -> None:
    hit = faults.check()
    if hit is not None:
        status, headers = hit
        raise HTTPException(status_code=status, detail="injected fault", headers=headers)


def rest_app(world: World, faults: Faults | None = None, page_size: int = 7) -> FastAPI:
    faults = faults or Faults()
    events = world.events
    app = FastAPI(title="Synthetic device events (legacy REST)")

    def encode(date: str) -> str:
        return base64.urlsafe_b64encode(date.encode()).decode()

    @app.get("/events")
    def list_events(cursor: str | None = None, limit: int = page_size) -> dict[str, Any]:
        _apply_faults(faults)
        limit = min(limit, page_size)
        after = base64.urlsafe_b64decode(cursor.encode()).decode() if cursor else ""
        # The bug: filtering by date alone drops events that share the boundary date.
        remaining = [e for e in events if e["date_received"] > after] if after else list(events)
        page = remaining[:limit]
        nxt = encode(page[-1]["date_received"]) if len(remaining) > limit else None
        return {"results": page, "next_cursor": nxt, "synthetic": True}

    @app.get("/events/by-date/{date}")
    def by_date(date: str) -> dict[str, Any]:
        _apply_faults(faults)
        return {"results": [e for e in events if e["date_received"] == date], "synthetic": True}

    @app.get("/events/count")
    def count() -> dict[str, int]:
        _apply_faults(faults)
        return {"total": len(events)}

    return app


@dataclass
class SoapState:
    drift_after: int | None = None
    requests: int = 0
    log: list[str] = field(default_factory=list)

    @property
    def version(self) -> int:
        return 2 if self.drift_after is not None and self.requests > self.drift_after else 1


SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"


def _wsdl(version: int) -> str:
    ns = f"urn:v2e:cmp:v{version}"
    lot, serial = ("lotNo", "serialNo") if version == 1 else ("lotNumber", "serial")
    return f"""<?xml version="1.0"?>
<definitions xmlns="http://schemas.xmlsoap.org/wsdl/" xmlns:tns="{ns}" targetNamespace="{ns}">
  <documentation>Synthetic complaint system, schema version {version}. Complaint fields:
    complaintId, received, productCode, brand, {lot}, {serial}, summary.</documentation>
  <message name="ListComplaintsRequest"><part name="since" type="xsd:string"/></message>
  <message name="GetComplaintRequest"><part name="complaintId" type="xsd:string"/></message>
  <portType name="ComplaintPort">
    <operation name="ListComplaints"/><operation name="GetComplaint"/>
  </portType>
</definitions>"""


def soap_app(world: World, faults: Faults | None = None, drift_after: int | None = None) -> FastAPI:
    faults = faults or Faults()
    state = SoapState(drift_after=drift_after)
    by_id = {c["complaint_id"]: c for c in world.soap_complaints}
    app = FastAPI(title="Synthetic complaint system (legacy SOAP)")
    app.state.soap = state

    def complaint_xml(c: dict[str, Any], version: int) -> etree._Element:
        ns = f"urn:v2e:cmp:v{version}"
        el = etree.Element(f"{{{ns}}}complaint")
        fields = [
            ("complaintId", c["complaint_id"]),
            ("received", c["received"]),
            ("productCode", c["product_code"]),
            ("brand", c["brand"]),
            ("lotNo" if version == 1 else "lotNumber", c["lot"]),
            ("serialNo" if version == 1 else "serial", c["serial"]),
            ("summary", c["summary"]),
        ]
        for name, value in fields:
            etree.SubElement(el, f"{{{ns}}}{name}").text = value
        return el

    @app.get("/soap")
    def wsdl(request: Request) -> Response:
        return Response(_wsdl(state.version), media_type="text/xml")

    @app.post("/soap")
    async def call(request: Request) -> Response:
        _apply_faults(faults)
        state.requests += 1
        try:
            doc = etree.fromstring(await request.body())
        except etree.XMLSyntaxError as exc:
            raise HTTPException(400, f"malformed SOAP envelope: {exc}") from exc
        body = doc.find(f"{{{SOAP_ENV}}}Body")
        if body is None or len(body) == 0:
            raise HTTPException(400, "no SOAP Body")
        op = etree.QName(body[0]).localname
        version = state.version
        ns = f"urn:v2e:cmp:v{version}"
        env = etree.Element(f"{{{SOAP_ENV}}}Envelope", nsmap={"soap": SOAP_ENV, "c": ns})
        out = etree.SubElement(
            etree.SubElement(env, f"{{{SOAP_ENV}}}Body"), f"{{{ns}}}{op}Response"
        )
        if op == "ListComplaints":
            since_el = body[0].find(".//{*}since")
            since = since_el.text if since_el is not None and since_el.text else ""
            for c in world.soap_complaints:
                if c["received"] > since:
                    etree.SubElement(out, f"{{{ns}}}complaintId").text = c["complaint_id"]
        elif op == "GetComplaint":
            cid_el = body[0].find(".//{*}complaintId")
            c = by_id.get(cid_el.text if cid_el is not None else "")
            if c is None:
                raise HTTPException(404, "unknown complaint")
            out.append(complaint_xml(c, version))
        else:
            raise HTTPException(400, f"unknown operation {op}")
        state.log.append(op)
        return Response(etree.tostring(env), media_type="text/xml")

    return app


@dataclass
class GatewayState:
    submissions: dict[str, dict[str, Any]] = field(default_factory=dict)


def gateway_app() -> FastAPI:
    state = GatewayState()
    app = FastAPI(title="eMDR gateway mock (local only; nothing is sent to the FDA)")
    app.state.gateway = state

    @app.post("/emdr")
    async def submit(request: Request) -> Response:
        xml = await request.body()
        res = validate(xml)
        ack_id = f"ACK-{uuid.uuid4().hex[:12]}"
        digest = hashlib.sha256(xml).hexdigest()
        status = "accepted" if res.ok else "rejected"
        state.submissions[ack_id] = {"sha256": digest, "status": status, "errors": res.errors}
        ack = etree.Element(
            "ack",
            ackId=ack_id,
            status=status,
            payloadSha256=digest,
            note="local mock; nothing was sent to the FDA",
        )
        for e in res.errors:
            etree.SubElement(ack, "error").text = e
        return Response(
            etree.tostring(ack, xml_declaration=True, encoding="UTF-8"),
            media_type="application/xml",
            status_code=200 if res.ok else 422,
        )

    @app.get("/emdr/{ack_id}")
    def status(ack_id: str) -> dict[str, Any]:
        if ack_id not in state.submissions:
            raise HTTPException(404, "unknown acknowledgement")
        return {"ack_id": ack_id, **state.submissions[ack_id]}

    return app
