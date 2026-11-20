"""Quality Workbench operations on recordkit: review, edit, lower, sign, export.

Every change is a new record version; nothing is overwritten. A human edit needs a
reason. Editing a rule-input fact re-runs the deterministic rule engine. Lowering a triage
outcome needs a written rationale and two distinct human approvals (the database enforces
the count). Signing requires a recent password re-authentication. Export builds the
eMDR-like XML only from the current version with its approvals, sends it to the local
gateway mock, stores the XML and the acknowledgement write-once, and records the export,
which the database refuses unless the approvals are bound to that exact version.
"""

from __future__ import annotations

import datetime as dt
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

import psycopg

from mdrkit.case import ComplaintCase, Grounded, fact_specs, get_fact, set_fact
from mdrkit.emdr import NotExportable, SignatureInfo, build
from mdrkit.risk_table import load_table
from mdrkit.rules import EnterpriseContext, triage
from mdrkit.transcript import Transcript
from recordkit.artifacts import ArtifactStore
from recordkit.records import Records

REAUTH_SECONDS = 120
ORDER = ["emergency_now", "five_day_review", "thirty_day", "needs_human", "not_reportable"]
LOWERING = {
    ("five_day_review", "thirty_day"),
    ("five_day_review", "not_reportable"),
    ("thirty_day", "not_reportable"),
    ("needs_human", "not_reportable"),
}


class WorkbenchError(Exception):
    pass


@dataclass
class User:
    sub: str
    name: str
    roles: list[str]
    auth_time: int
    scripted: bool = False


def _content(
    case: ComplaintCase,
    transcript: Transcript,
    audio_sha256: str | None,
    context: dict[str, Any],
    override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "case": json.loads(case.model_dump_json()),
        "transcript": transcript.model_dump(),
        "audio_sha256": audio_sha256,
        "context": context,
        "triage_override": override,
        "lowered_outcome": bool(override and override.get("lowered")),
        "synthetic": case.synthetic,
    }


def case_from(content: dict[str, Any]) -> ComplaintCase:
    return ComplaintCase.model_validate(content["case"])


class Workbench:
    def __init__(self, records: Records, artifacts: ArtifactStore) -> None:
        self.records = records
        self.artifacts = artifacts
        self.table = load_table()
        records.ensure_actor("system:rules", "system", "mdrkit rule engine")
        records.ensure_actor("system:intake", "system", "Intake pipeline")

    def ensure_user(self, user: User) -> None:
        self.records.ensure_actor(user.sub, "human", user.name, scripted=user.scripted)

    def create(
        self,
        case: ComplaintCase,
        transcript: Transcript,
        audio: bytes | None,
        context: dict[str, Any],
        creator: str,
        prompt_sha256: str | None = None,
    ) -> uuid.UUID:
        audio_sha = None
        if audio is not None:
            audio_sha = self.artifacts.put(audio)
            self.records.register_artifact(
                audio_sha, "audio", self.artifacts.uri(audio_sha), len(audio)
            )
        tx = json.dumps(transcript.model_dump(), sort_keys=True).encode()
        tx_sha = self.artifacts.put(tx)
        self.records.register_artifact(tx_sha, "transcript", self.artifacts.uri(tx_sha), len(tx))
        rid = self.records.create_record(
            "case", "system:intake", synthetic=case.synthetic, aware_at=case.aware_at
        )
        if audio_sha:
            self.records.link_artifact(rid, audio_sha, "audio")
        self.records.link_artifact(rid, tx_sha, "transcript")
        case = case.model_copy(update={"case_id": str(rid)})
        result = triage(case, self.table, EnterpriseContext(**context))
        case = case.model_copy(update={"triage": result})
        self.records.add_version(
            rid,
            _content(case, transcript, audio_sha, context),
            creator,
            prompt_sha256=prompt_sha256,
        )
        self.records.audit(
            rid,
            "system:rules",
            "triage",
            field_path="triage",
            new_value={"category": result.category, "rules": [h.rule_id for h in result.rule_path]},
        )
        return rid

    def current(self, rid: uuid.UUID) -> tuple[int, dict[str, Any]]:
        v = self.records.version(rid)
        return v.version, v.content

    def _retriage(self, case: ComplaintCase, context: dict[str, Any]) -> ComplaintCase:
        return case.model_copy(
            update={"triage": triage(case, self.table, EnterpriseContext(**context))}
        )

    def update_fact(
        self,
        rid: uuid.UUID,
        user: User,
        path: str,
        *,
        value: Any = None,
        confirm: bool = False,
        reason: str = "",
    ) -> int:
        if path not in fact_specs():
            raise WorkbenchError(f"unknown field {path}")
        if not reason.strip():
            raise WorkbenchError("a human change needs a reason")
        self.ensure_user(user)
        _, content = self.current(rid)
        case = case_from(content)
        old = get_fact(case, path)
        if confirm:
            if old.value is None:
                raise WorkbenchError("nothing to confirm: the field is empty")
            new = old.model_copy(update={"status": "confirmed", "source": "human"})
        else:
            new = Grounded(
                value=value,
                evidence=old.evidence,
                source="human",
                status="edited",
                note=f"edited by {user.name}",
            )
        case = set_fact(case, path, new)
        if fact_specs()[path].rule_input:
            case = self._retriage(case, content["context"])
        v = self.records.add_version(
            rid,
            _content(
                case,
                Transcript.model_validate(content["transcript"]),
                content["audio_sha256"],
                content["context"],
                content.get("triage_override"),
            ),
            user.sub,
            reason=reason,
        )
        self.records.audit(
            rid,
            user.sub,
            "confirm" if confirm else "edit",
            field_path=path,
            old_value=json.loads(old.model_dump_json()),
            new_value=json.loads(get_fact(case, path).model_dump_json()),
            reason=reason,
        )
        return v.version

    def lower_triage(self, rid: uuid.UUID, user: User, category: str, rationale: str) -> int:
        self.ensure_user(user)
        _, content = self.current(rid)
        case = case_from(content)
        assert case.triage is not None
        current = case.triage.category
        if (current, category) not in LOWERING:
            raise WorkbenchError(f"{current} -> {category} is not a lowering this workbench allows")
        if len(rationale.strip()) < 20:
            raise WorkbenchError("lowering an outcome needs a written rationale")
        new_triage = case.triage.model_copy(
            update={
                "category": category,
                "human_reasons": [
                    *case.triage.human_reasons,
                    f"lowered by {user.name}: {rationale}",
                ],
            }
        )
        case = case.model_copy(update={"triage": new_triage})
        override = {
            "lowered": True,
            "from": current,
            "to": category,
            "rationale": rationale,
            "by": user.sub,
        }
        v = self.records.add_version(
            rid,
            _content(
                case,
                Transcript.model_validate(content["transcript"]),
                content["audio_sha256"],
                content["context"],
                override,
            ),
            user.sub,
            reason=rationale,
            required_approvals=2,
        )
        self.records.audit(
            rid,
            user.sub,
            "edit",
            field_path="triage.category",
            old_value=current,
            new_value=category,
            reason=rationale,
        )
        return v.version

    def sign(self, rid: uuid.UUID, user: User, meaning: str) -> str:
        if time.time() - user.auth_time > REAUTH_SECONDS:
            raise WorkbenchError("re-authenticate before signing")
        if meaning == "approval" and not ({"reviewer", "approver"} & set(user.roles)):
            raise WorkbenchError("this account cannot approve")
        self.ensure_user(user)
        version, _ = self.current(rid)
        sig = self.records.sign(
            rid,
            version,
            user.sub,
            user.name,
            meaning,  # type: ignore[arg-type]
            auth_method="OIDC password re-authentication"
            + (" (scripted fixture)" if user.scripted else ""),
        )
        return str(sig.signature_id)

    def export(self, rid: uuid.UUID, user: User, send: Any) -> dict[str, Any]:
        """Build, send to the gateway mock, store, and record the export (fails closed)."""
        self.ensure_user(user)
        version, content = self.current(rid)
        v = self.records.version(rid, version)
        sigs = [
            SignatureInfo(s.printed_name, s.meaning, s.signed_at, s.content_sha256)
            for s in self.records.signatures(rid, version)
        ]
        state = self.records.signature_state(rid)
        if not state["exportable"]:
            raise WorkbenchError(
                f"export refused: {len(state['approvals'])} of "
                f"{state['required']} approvals on version {version}"
            )
        try:
            xml = build(
                case_from(content),
                version=version,
                content_sha256=v.content_sha256,
                signatures=sigs,
            )
        except NotExportable as exc:
            raise WorkbenchError(f"export refused: {exc}") from exc
        sha = self.artifacts.put(xml)
        self.records.register_artifact(sha, "emdr_xml", self.artifacts.uri(sha), len(xml))
        try:
            self.records.export(rid, sha, user.sub, "local eMDR gateway mock")
        except psycopg.Error as exc:
            raise WorkbenchError(f"export refused by the records database: {exc}") from exc
        status, ack = send(xml)
        ack_sha = self.artifacts.put(ack)
        self.records.register_artifact(ack_sha, "ack", self.artifacts.uri(ack_sha), len(ack))
        self.records.link_artifact(rid, ack_sha, "ack")
        self.records.audit(
            rid,
            user.sub,
            "note",
            field_path="gateway_ack",
            new_value={"status": status, "ack_sha256": ack_sha},
        )
        return {
            "xml_sha256": sha,
            "ack_sha256": ack_sha,
            "gateway_status": status,
            "exported_at": dt.datetime.now(dt.UTC).isoformat(),
        }
