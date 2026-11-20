"""Deterministic follow-up planner and the fixed call scripts.

The planner picks the next question from the facts the case model and the rules still
need, in a fixed priority order. Decision-critical questions (harm, intervention,
malfunction, identifiers, dates) use the fixed templates below; the LLM may rephrase only
questions marked non-critical. Identifiers are read back to the caller for confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from mdrkit.case import ComplaintCase, fact_specs, get_fact

DISCLAIMER = (
    "Before we start: this is a demonstration system, not a real reporting line. Nothing you "
    "say is sent to the FDA or any other regulator. If you or anyone else is in an emergency "
    "right now, please hang up and contact your local emergency services."
)
ESCALATION = (
    "This sounds like an emergency. Please hang up now and contact your local emergency "
    "services. This demonstration line cannot help with emergencies, and I cannot give "
    "medical advice. I am ending the intake now."
)
NO_ADVICE = (
    "I am not able to give medical advice. Please talk to your doctor or another health "
    "professional about anything to do with your health or treatment."
)
CLOSING = (
    "Thank you. I have recorded your report. A person will review it before anything else "
    "happens. Remember that this is a demonstration and nothing is sent to the FDA."
)

TEMPLATES: dict[str, str] = {
    "ongoing_emergency": "Is anyone in danger or having a medical emergency right now?",
    "death": "I am sorry to ask this. Did anyone die in connection with this event?",
    "life_threatening": "At any point, was the person's life in danger?",
    "permanent_impairment": "Did the event cause any lasting harm or permanent damage to the "
    "person's body or its functions?",
    "medical_intervention": "Did the person need medical or surgical treatment because of "
    "this event, for example to prevent lasting harm?",
    "malfunction": "Did the device fail to work the way it is supposed to?",
    "model_number": "What is the model number on the device or its label?",
    "lot_number": "What is the lot number on the device or its packaging?",
    "serial_number": "What is the serial number on the device?",
    "event_date": "On what date did this happen?",
    "brand_name": "What is the brand name of the device?",
    "common_name": "What kind of device is it?",
    "description": "Can you describe what happened, in your own words?",
    "udi": "If the label shows a UDI barcode number, could you read it to me?",
    "manufacturer": "Who makes the device?",
    "operator": "Who was using the device at the time: a health professional, the patient, or "
    "someone else?",
    "available_for_evaluation": "Do you still have the device, and could it be returned for "
    "evaluation?",
    "hospitalization": "Was anyone admitted to hospital, or kept in longer, because of this?",
    "patient_age": "How old was the person at the time?",
    "patient_sex": "What is the person's sex?",
    "patient_weight": "Do you know the person's approximate weight?",
    "health_professional": "Are you a health professional?",
    "occupation": "What is your occupation?",
}
READBACK = "I have the {label} as {value}. Is that correct?"

# Priority order: emergency first, then what the 803 rules read, then the identifiers a
# report needs, then context. Facts without a question (such as product code) are filled
# from systems of record, not asked.
PRIORITY: tuple[str, ...] = (
    "event.ongoing_emergency",
    "event.death",
    "event.life_threatening",
    "event.permanent_impairment",
    "event.intervention_to_prevent_impairment",
    "event.malfunction",
    "device.brand_name",
    "device.common_name",
    "device.model_number",
    "device.lot_number",
    "device.serial_number",
    "event.event_date",
    "event.description",
    "device.udi",
    "device.manufacturer",
    "device.operator",
    "event.hospitalization",
    "device.available_for_evaluation",
    "patient.age_years",
    "patient.sex",
    "reporter.health_professional",
)
SERIOUS_PATHS = (
    "event.life_threatening",
    "event.permanent_impairment",
    "event.intervention_to_prevent_impairment",
)
MAX_ATTEMPTS = 2


@dataclass
class PlannerState:
    asked: dict[str, int] = field(default_factory=dict)
    read_back: set[str] = field(default_factory=set)
    turns: int = 0


@dataclass(frozen=True)
class NextStep:
    kind: Literal["ask", "readback", "escalate", "close"]
    fact_path: str | None
    text: str
    template_id: str | None
    critical: bool
    llm_may_rephrase: bool


def _known(case: ComplaintCase, path: str) -> bool:
    g = get_fact(case, path)
    return g.value is not None and g.status != "unsupported"


def needed(case: ComplaintCase) -> list[str]:
    """Facts still needed, in priority order, given what is already known."""
    out = []
    death = get_fact(case, "event.death")
    death_known_true = death.value is True and death.status != "unsupported"
    for path in PRIORITY:
        if _known(case, path):
            continue
        if death_known_true and path in SERIOUS_PATHS:
            continue  # reportable already; serious-injury detail is not needed to decide
        out.append(path)
    return out


def next_step(case: ComplaintCase, state: PlannerState, max_turns: int = 24) -> NextStep:
    specs = fact_specs()
    emergency = get_fact(case, "event.ongoing_emergency")
    if emergency.value is True and emergency.status != "unsupported":
        return NextStep("escalate", "event.ongoing_emergency", ESCALATION, None, True, False)
    for path in PRIORITY:
        spec = specs[path]
        g = get_fact(case, path)
        if (
            spec.identifier
            and g.value is not None
            and g.status != "unsupported"
            and path not in state.read_back
        ):
            return NextStep(
                "readback",
                path,
                READBACK.format(label=spec.label.lower(), value=g.value),
                None,
                True,
                False,
            )
    if state.turns >= max_turns:
        return NextStep("close", None, CLOSING, None, False, False)
    for path in needed(case):
        if state.asked.get(path, 0) >= MAX_ATTEMPTS:
            continue
        spec = specs[path]
        assert spec.question is not None
        return NextStep(
            "ask", path, TEMPLATES[spec.question], spec.question, spec.critical, not spec.critical
        )
    return NextStep("close", None, CLOSING, None, False, False)


def record_step(state: PlannerState, step: NextStep) -> None:
    state.turns += 1
    if step.fact_path is None:
        return
    if step.kind == "ask":
        state.asked[step.fact_path] = state.asked.get(step.fact_path, 0) + 1
    elif step.kind == "readback":
        state.read_back.add(step.fact_path)
