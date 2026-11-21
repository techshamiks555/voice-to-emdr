# Agent Harness: design note

Status: Design (not built). Last updated 2026-11-21. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

The intake product needs an agent that works through tools it does not own (the legacy systems behind enterprise-sandbox, the ontology server, the rule engine), never decides what the rules decide, cannot reach the network when it runs code, and fails in ways that can be read and fixed. Frameworks hide the loop that matters most for that: what the model saw, what it was allowed to call, and why it stopped.

## Approach

- **Loop in plain code.** `loop.py` runs think-act-observe with one tool call per turn as structured JSON. Before a call runs, the harness checks that the tool exists, that the arguments validate against the tool's JSON Schema (variant v1) and that it is not the same call repeated past a limit (v1). Results are rendered for the context window either raw and cut at a fixed length (v0) or shaped (v1: nulls dropped, short fields such as cursors and errors first, compact separators, the cut marked). A progress note of successful calls survives history trimming (v1). Budgets: steps, tokens and wall time. Every turn is recorded with the full observation the model saw.
- **Prompts as files.** Each prompt is a file named by id and identified by its SHA-256; results record the hash.
- **MCP host.** One MCP session per episode; the synchronous loop runs in a worker thread and schedules tool calls onto the client's event loop. Servers: enterprise-sandbox's per-episode server (task tools only, never the hidden check), ontology-studio's server (lookup, check_codes, propose_change), and this module's mdrkit server (rule-derived triage and the planner; a disagreeing proposal routes to a human).
- **Scoring outside the channel.** For sandbox tasks the server writes the training reward and hidden-check result to a file the evaluator reads after the episode; the agent never sees it. Trials differ by sampling seed at a fixed temperature, so pass^k measures reliability (tau-bench's estimator, loopkit).
- **Gateway.** An OpenAI-compatible endpoint: routes are ordered backend chains; errors fall back; structured output that fails its schema escalates; every attempt is charged to the caller's token budget; identical requests come from the loopkit cache; each request is one GenAI span. Keys are stored as SHA-256 hashes.
- **Sandbox.** Tool code runs in a container with no network, a read-only root, one writable work directory, all capabilities dropped, no new privileges, the default seccomp profile, process and memory limits, an unprivileged user and a wall-clock timeout, on an image pinned by digest. Twelve escape probes report blocked out of attempted, with a positive control.
- **Triage.** A step-indexed validation log per failed trajectory (invalid calls, cut observations, ignored cursors, values traced to tool outputs or not, repeated failing calls, early submission, budget exhaustion, planted-instruction compliance), then one AgentRx category for the first violating step, rule-mapped.
- **Context P&L.** Exact Shapley values over prompt components (sampled when there are many), leave-one-out beside them, quality per 1,000 tokens, and a cached-prefix cost model.

## Budgets

- Model time: 6 hours on the build laptop CPU (no working GPU during the build). Trials are sized to that: few tasks, three trials each, one model.
- Gateway overhead: under 50 ms p95 with a cache miss against a local backend.
- Escapes: zero tolerated; any blocked-probe failure is a defect.

## Alternatives rejected

- LangGraph, the OpenAI Agents SDK or smolagents for the loop: each would hide exactly the checks this module exists to show. They are named as closest tools.
- A third-party gateway (LiteLLM): its two releases of 2026-03-24 carried credential-harvesting malware (GitHub advisory GHSA-5mg7-485q-xm76); an in-repo gateway with no dependency beyond FastAPI keeps the supply chain short.
- An LLM judge for triage (as AgentRx does): kept out for now so labels are reproducible offline; the mapping is in code.

## Risks

- Small local models fail long multi-step tasks for reasons no harness fixes; differences between variants may be zero with wide intervals.
- Rule-mapped triage labels only the first violation; it can miss the step a human would call critical.
- The sandbox depends on the host's rootless container runtime enforcing memory and process limits; the probes check that on each run.
