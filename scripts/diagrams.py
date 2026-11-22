# ruff: noqa: E501  (diagram text reads better unwrapped)
"""Generate the README's Mermaid diagrams from code and write them between markers.

The Part 803 decision tree comes from the rule engine's own rule table (mdrkit), so it
cannot drift from the rules. The three architecture views list the modules and stages as
built; the guard names, the triage categories and the planner's first question come from
code. With --check the script fails when the README is stale (used by CI).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from mdrkit.planner import PRIORITY, TEMPLATES
from mdrkit.rules import rule_table

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"


def _q(text: str) -> str:
    return text.replace('"', "'")


def business_view() -> str:
    return "\n".join(
        [
            "flowchart LR",
            '  caller(["Caller reports a device problem (synthetic in this build)"])',
            '  intake["AI intake asks the planner\'s follow-up questions; identifiers read back"]',
            '  facts["Facts drafted with proof: each field cites the caller\'s words and times"]',
            '  rules["Rules decide urgency and deadline (rule-derived)"]',
            '  review{{"A person reviews and signs"}}',
            '  emdr[("eMDR draft to a local mock gateway only")]',
            '  sos(["Emergency: caller told to contact local emergency services"])',
            "  caller --> intake --> facts --> rules --> review --> emdr",
            "  intake -. ongoing emergency .-> sos",
            "  classDef ai fill:#dbeafe,stroke:#1d4ed8",
            "  classDef human fill:#1f2937,color:#ffffff",
            "  class intake,facts ai",
            "  class review human",
        ]
    )


def logical_flow() -> str:
    first = TEMPLATES[next(iter(TEMPLATES))]
    categories = sorted({r["outcome"] for r in rule_table()} - {"reportable"})
    lines = [
        "flowchart TD",
        '  start(["Call starts"]) --> disc["Fixed disclaimer: demonstration, nothing goes to the FDA"]',
        f'  disc --> q1["First planner question: {_q(first)}"]',
        '  q1 --> ans["Caller answers"]',
        '  ans --> guard{"Distress-phrase guard"}',
        '  guard -- "emergency" --> esc(["Fixed escalation script; intake ends"])',
        '  guard -- "advice asked" --> noadv["Fixed no-advice reply"] --> extract',
        '  guard -- "otherwise" --> extract["LLM extracts the asked fact with a verbatim quote"]',
        '  extract --> ground{"Grounding check: quote in the caller\'s words, times match"}',
        '  ground -- "fails" --> unsup["Field marked unsupported (asked again at most twice)"] --> plan',
        '  ground -- "passes" --> plan{"Planner: decision facts still missing?"}',
        f'  plan -- "yes ({len(PRIORITY)} facts in priority order)" --> ans',
        '  plan -- "no" --> codes["Code suggestions (ontology); invalid codes rejected"]',
        '  codes --> tri{"Rule engine: category and deadline"}',
    ]
    for c in categories:
        lines.append(f'  tri --> c_{c}["{c}"]')
    lines += [
        '  c_five_day_review --> wb["Workbench: reviewer checks evidence, edits with a reason"]',
        "  c_thirty_day --> wb",
        "  c_needs_human --> wb",
        "  c_not_reportable --> wb",
        '  wb --> lower{"Lowering an outcome?"}',
        '  lower -- "yes" --> second["Written rationale and a second signature"] --> sign',
        '  lower -- "no" --> sign["E-signature bound to the exact record version"]',
        '  sign --> build["Build and validate the eMDR (reportable outcomes only)"] --> ack(["Local mock gateway acknowledges"])',
        "  classDef ai fill:#dbeafe,stroke:#1d4ed8",
        "  classDef human fill:#1f2937,color:#ffffff",
        "  class extract,codes ai",
        "  class wb,sign,second human",
    ]
    return "\n".join(lines)


def data_flow() -> str:
    return "\n".join(
        [
            "flowchart LR",
            "  subgraph offline[Build, evaluation and release, offline]",
            '    data[("Pinned public data: openFDA, eCFR, MT-Bench; GMDN stripped, PII scrubbed")]',
            '    onto["ontology-studio: signed ontology releases"]',
            '    fe["finetune-eval: judge validation, coding evals, training scripts"]',
            '    ah["agent-harness: ReAct loop, MCP host, locked sandbox, LLM gateway; trials on sandbox tasks, not in the call path"]',
            '    gate{{"release-gate: paired tests, golden suite, SLOs, aims check, approver signs"}}',
            "    data --> onto",
            "    data --> fe",
            "    onto --> gate",
            "    fe --> gate",
            "    ah --> gate",
            "  end",
            "  subgraph online[One call, local only]",
            '    vi["voice-intake: fixed texts, planner, local-model extraction; Piper TTS and faster-whisper STT in the audio loop"]',
            '    sug["ontology-studio: code suggestions as AI proposals"]',
            '    mdr["mdrkit: grounding, 803 rules, triage and deadline"]',
            '    wb["enterprise-sandbox Workbench: reviewer signs"]',
            '    mock[("eMDR gateway mock")]',
            "    vi --> sug",
            "    sug --> mdr",
            "    mdr --> wb",
            "    wb --> mock",
            "  end",
            "  subgraph records[Systems of record]",
            '    rk[("recordkit on PostgreSQL: versions, hash-chained audit, e-signatures")]',
            '    worm[("Write-once artifact store: audio, transcripts, eMDR XML, acks")]',
            '    s3[("S3 Object Lock: production mapping, not deployed")]',
            '    legacy[("Legacy systems: SOAP, REST, SFTP feed, quality DB, OIDC")]',
            "  end",
            '  fda(["FDA: not connected"])',
            "  onto -. pinned release .-> sug",
            "  wb --> rk",
            "  wb --> worm",
            "  worm -.-> s3",
            "  wb -. sign-in .-> legacy",
            "  ah --> legacy",
            "  gate -. promote or roll back .-> online",
            "  mock -. never sent .-x fda",
        ]
    )


def decision_tree() -> str:
    rules = {r["rule_id"]: r for r in rule_table()}

    def node(rid: str) -> str:
        r = rules[rid]
        return f'{rid}["{rid}: {_q(r["title"])}<br/><i>{_q(r["citation"])}</i>"]'

    lines = ["flowchart TD", f"  {node('R0')}"]
    lines.append('  R0 -- "yes" --> E(["emergency_now"])')
    lines.append(f'  R0 -- "no" --> {node("H3")}')
    lines.append('  H3 -- "conflict" --> NH(["needs_human"])')
    lines.append(f'  H3 -- "no conflict" --> {node("R1")}')
    lines.append(f'  R1 -- "no" --> {node("R2a")}')
    lines.append(f'  R2a -- "no" --> {node("R2b")}')
    lines.append(f'  R2b -- "no" --> {node("R2c")}')
    lines.append(f'  R2c -- "no" --> {node("R3")}')
    lines.append(f'  R3 -- "risk unknown" --> {node("H2")} --> NH')
    lines.append(f'  R3 -- "no, all facts known" --> {node("R6")} --> NR(["not_reportable"])')
    lines.append(f'  R3 -- "facts missing" --> {node("H1")} --> NH')
    lines.append('  REP{"Reportable"}')
    for rid in ("R1", "R2a", "R2b", "R2c", "R3"):
        lines.append(f'  {rid} -- "yes" --> REP')
    lines.append(f"  REP --> {node('R4a')}")
    lines.append('  R4a -- "yes" --> FIVE(["five_day_review"])')
    lines.append(f'  R4a -- "no" --> {node("R4b")}')
    lines.append('  R4b -- "yes" --> FIVE')
    lines.append(f'  R4b -- "status unknown" --> {node("H5")} --> NH')
    lines.append(f'  R4b -- "no" --> {node("R5")} --> THIRTY(["thirty_day"])')
    lines.append(f'  LLM["Model reading of the case"] -. disagrees .-> {node("H4")} --> NH')
    return "\n".join(lines)


BLOCKS = {
    "business-view": business_view,
    "logical-flow": logical_flow,
    "data-flow": data_flow,
    "decision-tree": decision_tree,
}


def render(text: str) -> str:
    for name, fn in BLOCKS.items():
        start, end = f"<!-- diagram:{name}:start -->", f"<!-- diagram:{name}:end -->"
        pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
        if not pattern.search(text):
            raise SystemExit(f"README is missing the markers for {name}")
        block = f"{start}\n```mermaid\n{fn()}\n```\n{end}"
        text = pattern.sub(lambda _m, b=block: b, text)
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail when the README is stale")
    args = ap.parse_args()
    old = README.read_text()
    new = render(old)
    if args.check:
        if new != old:
            print("README diagrams are stale: run make diagrams")
            return 1
        print("README diagrams are current")
        return 0
    README.write_text(new)
    print("README diagrams written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
