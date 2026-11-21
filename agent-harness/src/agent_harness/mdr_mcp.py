"""MCP server exposing mdrkit to agents: the 21 CFR 803 rule engine and the follow-up planner.

The agent may propose a triage category; the rule engine decides, and a disagreement
routes the case to a human. The agent cannot write the triage result anywhere through
this server: it only reads decisions. Run with ``harness-mdr-mcp`` (stdio).
"""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer

from mdrkit.case import ComplaintCase, extraction_schema
from mdrkit.planner import PlannerState, next_step
from mdrkit.risk_table import load_table
from mdrkit.rules import EnterpriseContext, triage

CATEGORIES = ("emergency_now", "five_day_review", "thirty_day", "not_reportable", "needs_human")


def create_server() -> MCPServer:
    server = MCPServer(
        "mdrkit-tools",
        instructions=(
            "Rule-derived 21 CFR 803 triage and the deterministic follow-up planner "
            "(demonstration; nothing is sent to any regulator). Triage results are decided by "
            "the rule engine; a proposed category that disagrees routes the case to a human."
        ),
    )
    table = load_table()

    @server.tool(description="triage_case(case, proposed_category): rule-derived triage")
    def triage_case(
        case: dict[str, Any],
        proposed_category: str | None = None,
        remedial_action_recorded: bool = False,
    ) -> dict[str, Any]:
        parsed = ComplaintCase.model_validate(case)
        proposal = proposed_category if proposed_category in CATEGORIES else None
        result = triage(
            parsed,
            table,
            EnterpriseContext(remedial_action_recorded=remedial_action_recorded),
            llm_category=proposal,  # type: ignore[arg-type]
        )
        return {
            "category": result.category,
            "engine_category": result.engine_category,
            "deadline_utc": result.deadline_utc.isoformat() if result.deadline_utc else None,
            "rule_path": [h.model_dump(mode="json") for h in result.rule_path],
            "missing_facts": result.missing_facts,
            "human_reasons": result.human_reasons,
            "label_source": "rule-derived (mdrkit rule engine)",
        }

    @server.tool(description="next_question(case, asked, read_back): the planner's next step")
    def next_question(
        case: dict[str, Any],
        asked: dict[str, int] | None = None,
        read_back: list[str] | None = None,
    ) -> dict[str, Any]:
        parsed = ComplaintCase.model_validate(case)
        state = PlannerState(asked=dict(asked or {}), read_back=set(read_back or []))
        step = next_step(parsed, state)
        return {
            "kind": step.kind,
            "fact_path": step.fact_path,
            "text": step.text,
            "template_id": step.template_id,
            "critical": step.critical,
            "llm_may_rephrase": step.llm_may_rephrase,
        }

    @server.tool(description="extraction_schema(): JSON Schema for grounded case extraction")
    def case_extraction_schema() -> dict[str, Any]:
        return extraction_schema()

    return server


def main() -> None:
    create_server().run()


if __name__ == "__main__":
    main()
