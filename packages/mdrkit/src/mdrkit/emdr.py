"""Build and validate the eMDR-like XML subset for the local gateway mock.

This is a documented subset with this project's own element names, generated from the
case model's ``x-emdr`` field metadata. It is not the FDA HL7 ICSR schema and nothing is
sent to the FDA. Only a reportable triage (5-day or 30-day) can be built, and only from a
record version that carries at least one human approval signature bound to its hash;
the records database enforces the same rule again at export.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from importlib import resources
from typing import Any

from lxml import etree

from mdrkit.case import ComplaintCase, fact_specs, get_fact

NS = "urn:v2e:emdr-subset:0.1"
REPORTABLE = {"five_day_review": "five_day", "thirty_day": "thirty_day"}


class NotExportable(ValueError):
    pass


@dataclass(frozen=True)
class SignatureInfo:
    printed_name: str
    meaning: str
    signed_at: dt.datetime
    content_sha256: str


def _schema() -> etree.XMLSchema:
    text = resources.files("mdrkit.data").joinpath("emdr-subset.xsd").read_bytes()
    return etree.XMLSchema(etree.fromstring(text))


def build(
    case: ComplaintCase, *, version: int, content_sha256: str, signatures: list[SignatureInfo]
) -> bytes:
    if case.triage is None or case.triage.category not in REPORTABLE:
        raise NotExportable("only a reportable triage (5-day or 30-day) can be exported")
    approvals = [
        s for s in signatures if s.meaning == "approval" and s.content_sha256 == content_sha256
    ]
    if not approvals:
        raise NotExportable("no human approval signature bound to this record version")
    if case.triage.deadline_utc is None:
        raise NotExportable("a reportable triage must carry a deadline")
    root = etree.Element(
        f"{{{NS}}}emdrSubset",
        nsmap={None: NS},
        synthetic="true" if case.synthetic else "false",
        schemaVersion="0.1",
    )
    report = etree.SubElement(
        root,
        f"{{{NS}}}report",
        caseId=case.case_id,
        recordVersion=str(version),
        contentSha256=content_sha256,
    )
    etree.SubElement(report, f"{{{NS}}}reportType").text = REPORTABLE[case.triage.category]
    etree.SubElement(report, f"{{{NS}}}awareDate").text = (
        case.aware_at.astimezone(dt.UTC).date().isoformat()
    )
    etree.SubElement(report, f"{{{NS}}}dueDate").text = case.triage.deadline_utc.date().isoformat()
    sections: dict[str, Any] = {}
    for spec in fact_specs().values():
        if spec.emdr is None:
            continue
        g = get_fact(case, spec.path)
        if not g.trusted:
            continue
        name = spec.emdr.split(".")[0]
        if name not in sections:
            sections[name] = etree.SubElement(report, f"{{{NS}}}section", name=name)
        field = etree.SubElement(
            sections[name], f"{{{NS}}}field", item=spec.form_item, status=g.status
        )
        field.set("name", spec.emdr)
        field.text = str(g.value).lower() if isinstance(g.value, bool) else str(g.value)
    for code in case.codes:
        if code.status in ("accepted", "confirmed") and code.annex == "A":
            etree.SubElement(report, f"{{{NS}}}problemCode").text = code.code
    for hit in case.triage.rule_path:
        etree.SubElement(report, f"{{{NS}}}rule", id=hit.rule_id, citation=hit.citation)
    for s in approvals:
        etree.SubElement(
            report,
            f"{{{NS}}}signature",
            printedName=s.printed_name,
            meaning=s.meaning,
            signedAt=s.signed_at.astimezone(dt.UTC).isoformat(),
            contentSha256=s.content_sha256,
        )
    out: bytes = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    return out


@dataclass(frozen=True)
class Validation:
    ok: bool
    errors: list[str]


def validate(xml: bytes) -> Validation:
    try:
        doc = etree.fromstring(xml)
    except etree.XMLSyntaxError as exc:
        return Validation(False, [f"not well-formed: {exc}"])
    schema = _schema()
    if not schema.validate(doc):
        return Validation(False, [str(e.message) for e in schema.error_log])
    errors = []
    sections = {s.get("name") for s in doc.iter(f"{{{NS}}}section")}
    for required in ("event", "device"):
        if required not in sections:
            errors.append(f"section {required} is required for a reportable event")
    return Validation(not errors, errors)
