"""mdrkit over MCP: the rule engine decides; a disagreeing proposal goes to a human."""

import asyncio

from mcp import Client

from agent_harness.mdr_mcp import create_server
from mdrkit.risk_table import load_table
from mdrkit.synthetic import generate_cards, truth_case


def card_of(kind):
    return next(c for c in generate_cards(60, 5, load_table()) if c.kind == kind)


def test_rule_engine_decides_and_disagreement_routes_to_a_human():
    case = truth_case(card_of("death")).model_dump(mode="json")

    async def run():
        async with Client(create_server()) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            agreed = await client.call_tool("triage_case", {"case": case})
            disputed = await client.call_tool(
                "triage_case", {"case": case, "proposed_category": "not_reportable"}
            )
            step = await client.call_tool("next_question", {"case": case})
            return names, agreed.structured_content, disputed.structured_content, step

    names, agreed, disputed, step = asyncio.run(run())
    assert names == {"triage_case", "next_question", "case_extraction_schema"}
    assert agreed["category"] == "thirty_day" and agreed["deadline_utc"]
    assert agreed["label_source"].startswith("rule-derived")
    assert agreed["rule_path"] and all("CFR" in h["citation"] for h in agreed["rule_path"])
    assert disputed["category"] == "needs_human" and disputed["engine_category"] == "thirty_day"
    assert step.structured_content["kind"] in ("ask", "readback", "close", "escalate")
