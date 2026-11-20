"""The complaint case model: the single source of truth for every field list.

Each fact is a ``Grounded`` value with transcript evidence. Field metadata (``fact``)
records the Form FDA 3500A item it maps to (09/2025 edition), whether the 21 CFR 803
rules read it, whether it is decision-critical (asked with a fixed template), and
whether it is an identifier that must be read back to the caller. The extraction JSON
Schema, the planner's required facts, the Workbench form, the eMDR mapping and the eval
labels are all generated from these models by ``iter_facts`` and ``extraction_schema``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Generic, Literal, TypeVar, get_args

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

Status = Literal["grounded", "unsupported", "confirmed", "edited"]
TRUSTED: frozenset[str] = frozenset({"grounded", "confirmed", "edited"})


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    utterance_id: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    quote: str = Field(min_length=1)


class Grounded(BaseModel, Generic[T]):
    """A fact with its evidence. Only grounded, confirmed or edited facts are trusted."""

    model_config = ConfigDict(extra="forbid")

    value: T | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    source: Literal["ai", "human"] = "ai"
    status: Status = "unsupported"
    note: str = ""

    @property
    def trusted(self) -> bool:
        return self.status in TRUSTED and self.value is not None


def fact(
    item: str,
    label: str,
    *,
    rule_input: bool = False,
    critical: bool = False,
    identifier: bool = False,
    question: str | None = None,
    emdr: str | None = None,
) -> dict[str, Any]:
    """Metadata attached to a case field through ``json_schema_extra``."""
    return {
        "x-form-item": item,
        "x-label": label,
        "x-rule-input": rule_input,
        "x-critical": critical,
        "x-identifier": identifier,
        "x-question": question,
        "x-emdr": emdr,
    }


def _g(**meta: Any) -> Any:
    return Field(default_factory=Grounded, json_schema_extra=fact(**meta))


Sex = Literal["female", "male", "unknown"]
Operator = Literal["health_professional", "patient_or_consumer", "other"]


class PatientInfo(BaseModel):  # Form 3500A section A
    model_config = ConfigDict(extra="forbid")

    age_years: Grounded[int] = _g(
        item="A2", label="Age at time of event", question="patient_age", emdr="patient.age"
    )
    sex: Grounded[Sex] = _g(item="A3", label="Sex", question="patient_sex", emdr="patient.sex")
    weight_kg: Grounded[float] = _g(
        item="A4", label="Weight (kg)", question="patient_weight", emdr="patient.weight"
    )


class EventFacts(BaseModel):  # Form 3500A section B, and the facts the 803 rules read
    model_config = ConfigDict(extra="forbid")

    ongoing_emergency: Grounded[bool] = _g(
        item="intake",
        label="Caller describes an ongoing emergency",
        rule_input=True,
        critical=True,
        question="ongoing_emergency",
    )
    death: Grounded[bool] = _g(
        item="B2",
        label="Outcome: death",
        rule_input=True,
        critical=True,
        question="death",
        emdr="event.outcome.death",
    )
    life_threatening: Grounded[bool] = _g(
        item="B2",
        label="Outcome: life-threatening",
        rule_input=True,
        critical=True,
        question="life_threatening",
        emdr="event.outcome.life_threatening",
    )
    permanent_impairment: Grounded[bool] = _g(
        item="B2",
        label="Outcome: disability or permanent damage",
        rule_input=True,
        critical=True,
        question="permanent_impairment",
        emdr="event.outcome.disability",
    )
    intervention_to_prevent_impairment: Grounded[bool] = _g(
        item="B2",
        label="Outcome: required intervention to prevent permanent impairment",
        rule_input=True,
        critical=True,
        question="medical_intervention",
        emdr="event.outcome.required_intervention",
    )
    hospitalization: Grounded[bool] = _g(
        item="B2",
        label="Outcome: hospitalization",
        question="hospitalization",
        emdr="event.outcome.hospitalization",
    )
    malfunction: Grounded[bool] = _g(
        item="H1",
        label="Device failed to perform as intended",
        rule_input=True,
        critical=True,
        question="malfunction",
        emdr="device_manufacturer.event_type.malfunction",
    )
    event_date: Grounded[dt.date] = _g(
        item="B3",
        label="Date of event",
        rule_input=True,
        critical=True,
        identifier=True,
        question="event_date",
        emdr="event.date",
    )
    description: Grounded[str] = _g(
        item="B5",
        label="Describe event or problem",
        question="description",
        emdr="event.description",
    )


class SuspectDevice(BaseModel):  # Form 3500A section D
    model_config = ConfigDict(extra="forbid")

    brand_name: Grounded[str] = _g(
        item="D1", label="Brand name", question="brand_name", emdr="device.brand_name"
    )
    common_name: Grounded[str] = _g(
        item="D2b", label="Common device name", question="common_name", emdr="device.common_name"
    )
    product_code: Grounded[str] = _g(
        item="D2a", label="Product code (procode)", rule_input=True, emdr="device.product_code"
    )
    manufacturer: Grounded[str] = _g(
        item="D3", label="Manufacturer name", question="manufacturer", emdr="device.manufacturer"
    )
    model_number: Grounded[str] = _g(
        item="D4",
        label="Model number",
        critical=True,
        identifier=True,
        question="model_number",
        emdr="device.model_number",
    )
    lot_number: Grounded[str] = _g(
        item="D4",
        label="Lot number",
        critical=True,
        identifier=True,
        question="lot_number",
        emdr="device.lot_number",
    )
    serial_number: Grounded[str] = _g(
        item="D4",
        label="Serial number",
        critical=True,
        identifier=True,
        question="serial_number",
        emdr="device.serial_number",
    )
    udi: Grounded[str] = _g(
        item="D4",
        label="Unique device identifier (UDI)",
        identifier=True,
        question="udi",
        emdr="device.udi",
    )
    operator: Grounded[Operator] = _g(
        item="D5", label="Operator of device", question="operator", emdr="device.operator"
    )
    available_for_evaluation: Grounded[bool] = _g(
        item="D9",
        label="Device available for evaluation",
        question="available_for_evaluation",
        emdr="device.available_for_evaluation",
    )


class ReporterInfo(BaseModel):  # Form 3500A section E (no names or contact details kept)
    model_config = ConfigDict(extra="forbid")

    health_professional: Grounded[bool] = _g(
        item="E2",
        label="Reporter is a health professional",
        question="health_professional",
        emdr="reporter.health_professional",
    )
    occupation: Grounded[str] = _g(
        item="E3", label="Reporter occupation", question="occupation", emdr="reporter.occupation"
    )


class CodeProposal(BaseModel):
    """A proposed IMDRF code. The ontology release decides whether the code exists."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[A-G]\d{2,6}$")
    annex: Literal["A", "B", "C", "D", "E", "F", "G"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list)
    source: Literal["ai", "human"] = "ai"
    status: Literal[
        "proposed", "rejected_not_in_ontology", "low_confidence", "accepted", "confirmed"
    ] = "proposed"
    ontology_version: str | None = None


TriageCategory = Literal[
    "emergency_now", "five_day_review", "thirty_day", "not_reportable", "needs_human"
]


class RuleHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    citation: str
    finding: str
    facts: dict[str, Any] = Field(default_factory=dict)


class Triage(BaseModel):
    """Written by the rule engine only; labels are rule-derived."""

    model_config = ConfigDict(extra="forbid")

    category: TriageCategory
    rule_path: list[RuleHit]
    deadline_utc: dt.datetime | None
    engine_version: str
    rule_table_version: str
    risk_table_version: str
    engine_category: TriageCategory | None = None
    missing_facts: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    human_reasons: list[str] = Field(default_factory=list)


class ComplaintCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    synthetic: bool = True
    aware_at: dt.datetime
    patient: PatientInfo = Field(default_factory=PatientInfo)
    event: EventFacts = Field(default_factory=EventFacts)
    device: SuspectDevice = Field(default_factory=SuspectDevice)
    reporter: ReporterInfo = Field(default_factory=ReporterInfo)
    codes: list[CodeProposal] = Field(default_factory=list)
    triage: Triage | None = None


SECTIONS = ("patient", "event", "device", "reporter")


@dataclass(frozen=True)
class FactSpec:
    path: str
    section: str
    name: str
    form_item: str
    label: str
    value_type: str
    choices: tuple[str, ...]
    rule_input: bool
    critical: bool
    identifier: bool
    question: str | None
    emdr: str | None


def _value_type(annotation: Any) -> tuple[str, tuple[str, ...]]:
    inner = get_args(annotation.model_fields["value"].annotation)[0]
    if getattr(inner, "__origin__", None) is Literal:
        return "choice", tuple(get_args(inner))
    return {str: "text", bool: "boolean", int: "integer", float: "number", dt.date: "date"}[
        inner
    ], ()


def iter_facts() -> Iterator[FactSpec]:
    """Every fact in the case model, in form order, with its metadata."""
    for section in SECTIONS:
        model = ComplaintCase.model_fields[section].annotation
        assert isinstance(model, type) and issubclass(model, BaseModel)
        for name, info in model.model_fields.items():
            meta = info.json_schema_extra
            assert isinstance(meta, dict)
            vtype, choices = _value_type(info.annotation)
            yield FactSpec(
                path=f"{section}.{name}",
                section=section,
                name=name,
                form_item=str(meta["x-form-item"]),
                label=str(meta["x-label"]),
                value_type=vtype,
                choices=choices,
                rule_input=bool(meta["x-rule-input"]),
                critical=bool(meta["x-critical"]),
                identifier=bool(meta["x-identifier"]),
                question=meta["x-question"] if isinstance(meta["x-question"], str) else None,
                emdr=meta["x-emdr"] if isinstance(meta["x-emdr"], str) else None,
            )


def fact_specs() -> dict[str, FactSpec]:
    return {f.path: f for f in iter_facts()}


def get_fact(case: ComplaintCase, path: str) -> Grounded[Any]:
    section, name = path.split(".")
    value: Grounded[Any] = getattr(getattr(case, section), name)
    return value


def set_fact(case: ComplaintCase, path: str, value: Grounded[Any]) -> ComplaintCase:
    """Return a copy of the case with one fact replaced (cases are treated as immutable)."""
    section, name = path.split(".")
    current = getattr(case, section)
    annotation = type(current).model_fields[name].annotation
    # Validate through the field's own type so values are coerced (for example an ISO
    # string to a date) and a wrong type fails here rather than downstream.
    checked = annotation.model_validate(value.model_dump())
    sec = current.model_copy(update={name: checked})
    return case.model_copy(update={section: sec})


_JSON_TYPES = {
    "text": {"type": "string"},
    "boolean": {"type": "boolean"},
    "integer": {"type": "integer"},
    "number": {"type": "number"},
    "date": {"type": "string", "format": "date"},
}


def extraction_schema() -> dict[str, Any]:
    """JSON Schema for LLM extraction output, generated from the case model.

    The model may only propose a value and its evidence; status and source are set by
    the grounding verifier and by humans, never by the model.
    """
    evidence = Evidence.model_json_schema()
    evidence.pop("title", None)
    props: dict[str, Any] = {}
    for f in iter_facts():
        value = (
            {"type": "string", "enum": list(f.choices)}
            if f.value_type == "choice"
            else dict(_JSON_TYPES[f.value_type])
        )
        props[f.path] = {
            "type": "object",
            "description": f"{f.label} (Form 3500A {f.form_item})",
            "properties": {
                "value": {"anyOf": [value, {"type": "null"}]},
                "evidence": {"type": "array", "items": evidence},
            },
            "required": ["value", "evidence"],
            "additionalProperties": False,
        }
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def apply_extraction(case: ComplaintCase, output: dict[str, Any]) -> ComplaintCase:
    """Load LLM extraction output into the case as unverified AI proposals.

    Every field starts as ``unsupported``; only the grounding verifier can promote it.
    """
    for f in iter_facts():
        item = output.get(f.path)
        if not isinstance(item, dict) or item.get("value") is None:
            continue
        g: Grounded[Any] = Grounded(
            value=item["value"],
            evidence=[Evidence.model_validate(e) for e in item.get("evidence", [])],
            source="ai",
            status="unsupported",
        )
        case = set_fact(case, f.path, g)
    return ComplaintCase.model_validate(case.model_dump())
