"""Deterministic 21 CFR 803 triage for a manufacturer receiving a complaint.

The engine reads only facts whose status is grounded, confirmed or edited. It returns one
of five categories with the paragraphs behind the decision and a deadline counted from
the awareness date:

- ``emergency_now``: the caller describes an ongoing emergency (intake safety policy,
  not a Part 803 category); the escalation script runs and intake ends.
- ``five_day_review``: a reportable event plus a remedial action recorded to prevent an
  unreasonable risk of substantial harm (803.53(a)), or an FDA written request
  (803.53(b)); due 5 work days after awareness (803.3(y) work days).
- ``thirty_day``: death, serious injury, or a malfunction the versioned device-risk table
  marks as likely to cause or contribute to death or serious injury if it recurred
  (803.50(a)); due 30 calendar days after awareness.
- ``not_reportable``: every decision fact is known and none meets 803.3(o)(2).
- ``needs_human``: missing or conflicting decision facts, an unknown malfunction risk, an
  unknown remedial-action status on a reportable event, or an LLM reading that disagrees
  with the rules. Uncertainty never resolves to ``not_reportable`` without a human.

Labels produced here are rule-derived. The rule table below is also the source of the
Part 803 decision tree diagram.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from mdrkit.case import ComplaintCase, RuleHit, Triage, TriageCategory, get_fact
from mdrkit.risk_table import DeviceRiskTable
from mdrkit.workdays import add_work_days

ENGINE_VERSION = "mdrkit-rules 0.1.0"
REPORTABLE: frozenset[str] = frozenset({"five_day_review", "thirty_day"})


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    citation: str
    outcome: str


RULES: tuple[Rule, ...] = (
    Rule(
        "R0",
        "Caller describes an ongoing emergency",
        "Intake safety policy (not a Part 803 category)",
        "emergency_now",
    ),
    Rule(
        "R1",
        "Device may have caused or contributed to a death",
        "21 CFR 803.50(a)(1); 803.3(c); 803.3(o)(2)(i)",
        "reportable",
    ),
    Rule(
        "R2a", "Serious injury: life-threatening", "21 CFR 803.50(a)(1); 803.3(w)(1)", "reportable"
    ),
    Rule(
        "R2b",
        "Serious injury: permanent impairment or damage",
        "21 CFR 803.50(a)(1); 803.3(w)(2)",
        "reportable",
    ),
    Rule(
        "R2c",
        "Serious injury: intervention needed to preclude permanent impairment",
        "21 CFR 803.50(a)(1); 803.3(w)(3)",
        "reportable",
    ),
    Rule(
        "R3",
        "Malfunction likely to cause or contribute to death or serious injury if it recurred "
        "(device-risk table)",
        "21 CFR 803.50(a)(2); 803.3(k); 803.3(o)(2)(ii)",
        "reportable",
    ),
    Rule(
        "R4a",
        "Remedial action recorded to prevent unreasonable risk of substantial harm",
        "21 CFR 803.53(a); 803.10(c)(2)(i)",
        "five_day_review",
    ),
    Rule(
        "R4b",
        "FDA written request for 5-day reports",
        "21 CFR 803.53(b); 803.10(c)(2)(ii)",
        "five_day_review",
    ),
    Rule(
        "R5",
        "Reportable event without a 5-day trigger",
        "21 CFR 803.50(a); 803.10(c)(1)",
        "thirty_day",
    ),
    Rule(
        "R6",
        "All decision facts known and none meets the reportable-event definition",
        "21 CFR 803.3(o)(2) not met; basis kept in the MDR file under 803.20(c)(2) and 803.18",
        "not_reportable",
    ),
    Rule(
        "H1",
        "Decision facts missing or unsupported",
        "Recall-first policy: uncertainty goes to a human",
        "needs_human",
    ),
    Rule(
        "H2",
        "Malfunction risk for this device is unknown in the device-risk table",
        "21 CFR 803.50(a)(2) needs a likelihood judgment; a human decides",
        "needs_human",
    ),
    Rule(
        "H3",
        "Decision facts conflict",
        "Recall-first policy: conflicts go to a human",
        "needs_human",
    ),
    Rule(
        "H4",
        "The LLM's reading disagrees with the rules",
        "Design rule: the LLM cannot override the rule engine",
        "needs_human",
    ),
    Rule(
        "H5",
        "Remedial-action status unknown for a reportable event (a 5-day report may apply)",
        "21 CFR 803.53(a)",
        "needs_human",
    ),
)
RULE_BY_ID = {r.rule_id: r for r in RULES}
RULE_TABLE_VERSION = (
    "sha256:" + hashlib.sha256(json.dumps([asdict(r) for r in RULES]).encode()).hexdigest()[:16]
)

HARM_FACTS = (
    "event.death",
    "event.life_threatening",
    "event.permanent_impairment",
    "event.intervention_to_prevent_impairment",
)
SERIOUS = {
    "event.life_threatening": "R2a",
    "event.permanent_impairment": "R2b",
    "event.intervention_to_prevent_impairment": "R2c",
}


@dataclass(frozen=True)
class EnterpriseContext:
    """Facts from systems of record, not from the caller."""

    remedial_action_recorded: bool | None = None
    fda_written_request: bool = False


def _hit(rule_id: str, finding: str, **facts: Any) -> RuleHit:
    r = RULE_BY_ID[rule_id]
    return RuleHit(rule_id=rule_id, citation=r.citation, finding=finding, facts=facts)


def _trusted(case: ComplaintCase, path: str) -> Any:
    g = get_fact(case, path)
    return g.value if g.trusted else None


def deadline_for(category: str, aware_at: dt.datetime) -> dt.datetime | None:
    """End of the due day in UTC; the awareness day itself is day zero."""
    aware = aware_at.astimezone(dt.UTC).date()
    if category == "five_day_review":
        due = add_work_days(aware, 5)
    elif category == "thirty_day":
        due = aware + dt.timedelta(days=30)
    else:
        return None
    return dt.datetime.combine(due, dt.time(23, 59, 59), tzinfo=dt.UTC)


def conflicts(case: ComplaintCase) -> list[str]:
    found = []
    event_date = _trusted(case, "event.event_date")
    if event_date is not None and event_date > case.aware_at.astimezone(dt.UTC).date():
        found.append("event date is after the awareness date")
    return found


def triage(
    case: ComplaintCase,
    risk_table: DeviceRiskTable,
    context: EnterpriseContext | None = None,
    llm_category: TriageCategory | None = None,
) -> Triage:
    ctx = context or EnterpriseContext()
    path: list[RuleHit] = []
    missing: list[str] = []
    human: list[str] = []

    def done(
        category: TriageCategory,
        engine_category: TriageCategory | None,
        deadline_category: str | None = None,
    ) -> Triage:
        return Triage(
            category=category,
            rule_path=path,
            deadline_utc=deadline_for(deadline_category or category, case.aware_at),
            engine_version=ENGINE_VERSION,
            rule_table_version=RULE_TABLE_VERSION,
            risk_table_version=risk_table.version,
            engine_category=engine_category,
            missing_facts=missing,
            conflicts=found_conflicts,
            human_reasons=human,
        )

    found_conflicts = conflicts(case)

    if _trusted(case, "event.ongoing_emergency") is True:
        path.append(_hit("R0", "caller describes an ongoing emergency", ongoing_emergency=True))
        human.append(
            "intake ended by the escalation script; reportability is decided by a "
            "human after follow-up"
        )
        return done("emergency_now", "emergency_now")

    values = {p: _trusted(case, p) for p in (*HARM_FACTS, "event.malfunction")}
    reportable = False
    if values["event.death"] is True:
        path.append(_hit("R1", "death reported", death=True))
        reportable = True
    for fact_path, rid in SERIOUS.items():
        if values[fact_path] is True:
            path.append(_hit(rid, RULE_BY_ID[rid].title, **{fact_path: True}))
            reportable = True

    product_code = _trusted(case, "device.product_code")
    risk = risk_table.risk(product_code)
    if values["event.malfunction"] is True and risk == "likely":
        entry = risk_table.lookup(product_code)
        path.append(
            _hit(
                "R3",
                "malfunction on a device the risk table marks likely",
                product_code=product_code,
                malfunction_risk=risk,
                basis=entry.basis if entry else "",
            )
        )
        reportable = True

    engine: TriageCategory
    if reportable:
        if ctx.remedial_action_recorded is True:
            path.append(
                _hit(
                    "R4a",
                    "remedial action recorded for this device or lot",
                    remedial_action_recorded=True,
                )
            )
            engine = "five_day_review"
        elif ctx.fda_written_request:
            path.append(_hit("R4b", "FDA written request in force", fda_written_request=True))
            engine = "five_day_review"
        else:
            path.append(_hit("R5", "no 5-day trigger found"))
            engine = "thirty_day"
        if engine == "thirty_day" and ctx.remedial_action_recorded is None:
            path.append(_hit("H5", "remedial-action status unknown"))
            human.append("remedial-action status unknown: a 5-day report may apply")
            return done("needs_human", engine, "five_day_review")
    else:
        missing = [p for p, v in values.items() if v is None]
        if values["event.malfunction"] is True and risk == "unknown":
            path.append(
                _hit("H2", "malfunction risk unknown for this device", product_code=product_code)
            )
            human.append("malfunction risk for this device needs a human judgment")
        if missing:
            path.append(_hit("H1", "decision facts missing or unsupported", missing=missing))
            human.append("missing or unsupported decision facts: " + ", ".join(missing))
        if human:
            return done("needs_human", None, "thirty_day")
        path.append(
            _hit(
                "R6",
                "no reportable-event criterion met",
                **{p.split(".")[1]: v for p, v in values.items()},
                malfunction_risk=risk if values["event.malfunction"] else "n/a",
            )
        )
        engine = "not_reportable"

    if found_conflicts:
        path.append(_hit("H3", "; ".join(found_conflicts)))
        human.append("conflicting facts: " + "; ".join(found_conflicts))
    if llm_category is not None and llm_category != engine:
        path.append(
            _hit(
                "H4",
                f"LLM proposed {llm_category}, rules give {engine}",
                llm_category=llm_category,
                engine_category=engine,
            )
        )
        human.append(f"LLM reading ({llm_category}) disagrees with the rules ({engine})")
    if human:
        deadline = engine if engine in REPORTABLE else "thirty_day"
        return done("needs_human", engine, deadline)
    return done(engine, engine)


def rule_table() -> list[dict[str, str]]:
    """The rule table as plain rows, for the decision-tree diagram and documentation."""
    return [asdict(r) for r in RULES]
