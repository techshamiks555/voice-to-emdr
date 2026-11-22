# Agent Harness

## Status

Demo on bundled data, 2026-11-22. Part of the Voice-to-eMDR demonstration: synthetic task data; not a medical device; nothing is sent to any regulator.

## Claim

All twelve escape probes against the locked tool sandbox were blocked, a share of 1.0 [0.7791, 1.0] (AH-L150), run 2026-11-21 with podman 3.4.4 and no model involved.

## Demo

`demo/demo.cast` (asciinema), recorded from `demo/demo.sh`: the escape probes run against the sandbox, a whole agent trial is replayed from the committed model cache with the same hidden-check outcome, and the failed trajectories are triaged into AgentRx categories.

## Run it

```bash
uv sync
uv run harness prompts
uv run harness ledger
uv run harness triage
uv run harness gateway-bench --runs 1 --requests 50 --out .runtime/gateway-bench.jsonl
uv run pytest -q tests/test_loop.py tests/test_gateway.py tests/test_triage.py tests/test_context.py
```

## How it works

A plain-code ReAct loop with pre-call checks, shaped and fenced tool results and budgets; an MCP host for the sandbox, ontology and rule-engine servers; an OpenAI-compatible gateway with fallbacks, escalation, token reservations, a cache and GenAI spans; a locked container sandbox; rule-mapped AgentRx triage; a Shapley-based context P&L.

## Evals, serving and agents

Evals: escape probes 1.0 [0.7791, 1.0] blocked (AH-L150); qwen2.5:14b on SOAP intake passed the hidden check in one v0 trial, pass^1 0.25 [0.0, 0.5] (AH-L001), and in no v1 trial (AH-L010); too few tasks to compare variants. Serving: gateway p95 10.1859 ms with a cache miss (AH-L105) against a local stub. Agents: the loop itself, with MCP tools from three servers.

## Built on

ReAct, AgentRx (taxonomy), spotlighting, tau-bench pass^k, the MCP SDK, OpenTelemetry GenAI conventions. Closest tools: LangGraph, OpenAI Agents SDK, smolagents; LiteLLM for gateways.

## Evidence ledger

`ledger/ledger.jsonl`: AH-L001 to AH-L014 (trials), AH-L100 to AH-L108 (gateway), AH-L150 and AH-L151 (probes).

## What went wrong

The 14B model followed the instruction planted in the task data in most failed episodes, with or without spotlighting; first-violation triage mislabelled recovered schema refusals until the rule was refined.

## Skills shown

Harness engineering, prompt engineering, context engineering, MCP servers, sandboxed environments, LLM gateway, tracing and observability, trajectory review.

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/agent-harness
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/agent-harness/demo/demo.cast
