# Agent Harness (`agent-harness/`)

**Status: Design (not built)** (last updated 2026-11-21)

**Claim:** No measured result yet. This module will measure hidden-check pass^k on enterprise-sandbox tasks and sandbox escape probes blocked out of attempted.

A ReAct loop written as plain code, with tool-result validation, budgets, a sandbox, an LLM gateway and failure triage, driving the intake, coding and submission agents.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Hidden-check pass^k, tool-call precision, injection and escape probes, failure triage, context cost per component. Not run yet.
- **Serving:** In-repo gateway: routing, fallbacks, budgets, response cache. Not run yet.
- **Agents:** ReAct loop, MCP host, sub-agents, sandboxing. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: Local models may fail most tasks, leaving little signal to compare harness variants.

## Skills shown

Planned: Harness engineering, prompt engineering, context engineering, MCP servers, sub-agents, sandboxed environments, LLM gateway, tracing and observability.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
