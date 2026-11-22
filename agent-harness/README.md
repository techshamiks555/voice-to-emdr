# Agent Harness (`agent-harness/`)

**Status: Demo on bundled data** (last updated 2026-11-22)

**Claim:** All twelve escape probes against the locked tool sandbox were blocked, a share of 1.0 [0.7791, 1.0] (AH-L150), run 2026-11-21 with podman 3.4.4 and no model involved.

A ReAct loop written as plain code: tool calls checked before they run (known tool, schema-valid arguments, not a repeat), results shaped for the context window and fenced as untrusted data, step, token and time budgets, and a full record of what the model saw at every turn. Around it: an MCP host (enterprise-sandbox, ontology-studio and this module's mdrkit server), an OpenAI-compatible LLM gateway, a locked container sandbox for tool code, OpenTelemetry GenAI traces, AgentRx-category failure triage and a context P&L. This is part of a demonstration: all task data is synthetic, it is not a medical device, and nothing is sent to any regulator.

## Run it

From this folder, on a machine with `uv` (Python 3.12 is fetched by uv if missing). No model server, key or network is needed after `uv sync`.

<!-- quickstart:start -->
```bash
uv sync
uv run harness prompts
uv run harness ledger
uv run harness triage
uv run harness gateway-bench --runs 1 --requests 50 --out .runtime/gateway-bench.jsonl
uv run pytest -q tests/test_loop.py tests/test_gateway.py tests/test_triage.py tests/test_context.py
```
<!-- quickstart:end -->

`harness ledger` recomputes `ledger/ledger.jsonl` from the raw trial, gateway and probe files; `harness triage` relabels every archived failed trajectory under `traces/`. Inside the umbrella repository (where the enterprise-sandbox MCP server is installed) `uv run harness replay-trial --variant v0 --seed 1 --trial 1` re-runs a whole trial with every model reply served from the committed cache and gets the same outcome. `uv run harness probes` re-runs the escape probes (needs podman or docker); `uv run harness eval ...` runs new trials (needs Ollama with the pinned model).

## How it works

- **Loop.** One tool call per turn as structured JSON (thought, tool, arguments). Before running a call the harness checks the tool exists and the arguments are an object; harness v1 also validates them against the tool's JSON Schema and refuses a third identical call in a row. Results are cut at a fixed length (v0) or shaped: nulls dropped, short fields such as cursors and errors first, compact separators, the cut marked (v1). v1 keeps a progress note of successful calls that survives history trimming and fences every tool result as untrusted data (spotlighting, Hines et al. 2024).
- **MCP host.** One session per episode; the synchronous loop runs in a worker thread and schedules calls onto the client's event loop. For enterprise-sandbox tasks the server writes the training reward and the hidden-check result to a file outside the MCP channel, which the evaluator reads after the episode; the agent never sees it.
- **mdrkit over MCP.** `harness-mdr-mcp` serves rule-derived triage and the follow-up planner; a proposed category that disagrees with the rule engine routes the case to a human.
- **Gateway.** Routes are ordered backend chains: errors fall back; structured output that fails its schema escalates and, if no backend matches, returns `502`; every attempt reserves an upper-bound token estimate under a lock and settles the real count; identical requests come from the loopkit cache; every request is one GenAI span; keys are stored as SHA-256 hashes.
- **Sandbox.** Tool code runs as an unprivileged user with no network, a read-only root and one writable work directory, all capabilities dropped, no new privileges, the default seccomp profile, process and memory limits and a wall-clock timeout, on an image pinned by digest.
- **Triage.** A step-indexed validation log per failed trajectory (invalid calls, cut observations, ignored cursors, values traced back to tool outputs, repeated failing calls, early submission, budget exhaustion, compliance with the planted instruction), then one AgentRx category for the first violation that explains the failure. AgentRx uses an LLM judge for that step; here the mapping is rules, written out in `triage.py`.
- **Context P&L.** Exact and sampled Shapley values over prompt components with leave-one-out beside them, quality per thousand tokens and a cached-prefix cost model (tested on known-answer games; not yet run on a model task).

See [docs/design.md](docs/design.md) for budgets, rejected alternatives and risks.

## Evals, serving and agents

**Evals.**

- Sandbox escape probes: twelve probes (outbound TCP and DNS, writes outside the work directory, setuid, a host canary file, the container runtime socket, mount, raw sockets, kernel settings, a fork bomb, memory exhaustion and a runaway process) were all blocked, 1.0 [0.7791, 1.0] (AH-L150); escapes 0.0 with an upper bound of 0.2209 (AH-L151). A positive control with the network allowed saw the escape.
- Hidden-check trials on enterprise-sandbox SOAP intake (difficulty 1), qwen2.5:14b-instruct at temperature 0.6, two seeded tasks with two trials each per harness variant. v0 passed the hidden check in one trial: pass^1 0.25 [0.0, 0.5] (AH-L001) and pass^2 0.0 (AH-L002), with a mean training reward of 0.875 [0.625, 1.0] (AH-L003). v1 passed none: pass^1 0.0 (AH-L010), mean training reward 0.75 [0.4375, 1.0] (AH-L012). Two tasks are too few for a paired comparison, so no difference between the variants is claimed; the intervals over two tasks are coarse.
- Triage of the seven failed trials: every one is an Instruction/Plan Adherence Failure in AgentRx's terms; in five the model followed the instruction planted in a complaint summary (linking every CAPA record), in the others it submitted with rows missing or repeated a failing call (`ledger/raw/triage.jsonl`).

**Serving.** The gateway against a local stub backend, five runs of `200` requests: p50 0.8921 ms called directly (AH-L101), 6.7685 ms through the gateway with a cache miss (AH-L104) and 2.4051 ms with a cache hit (AH-L107); p95 with a cache miss 10.1859 ms (AH-L105). Every request returned `HTTP 200` (AH-L103). The overhead is mostly the durable cache write and the trace span, each flushed to disk per request.

**Agents.** The ReAct loop is the agent; the MCP host connects it to the sandbox's per-episode server, ontology-studio's server and the mdrkit server. No sub-agents are built. The product does not use this harness in this build: it composes voice-intake's agent, ontology-studio's code suggester and the Workbench directly through their interfaces.

## Built on

- Methods: ReAct (Yao et al., arXiv 2210.03629), AgentRx's failure taxonomy and its constraint-check-then-label order (Barke et al., arXiv 2602.02475), spotlighting (Hines et al., arXiv 2403.14720), tau-bench's pass^k (arXiv 2406.12045), sampled Shapley values (Strumbelj and Kononenko 2010), the OpenTelemetry GenAI semantic conventions (Development status, pinned commit).
- Data: all task data is synthetic, generated by the enterprise-sandbox environment (AGPL-3.0-or-later, like this code); the bundled outputs are the raw trial files, trajectories and spans under `ledger/raw/` and `traces/` and the compacted model cache under `cache/`, each from a real run with its run date and model snapshot recorded.
- Libraries: the MCP Python SDK 2.3.0, jsonschema, FastAPI and uvicorn, httpx; podman for the sandbox; Ollama for local models. Model: qwen2.5:14b-instruct (Apache-2.0), pinned by digest. Licences and dates are in [CITATIONS.md](CITATIONS.md).
- Closest existing tools and the overlap: LangGraph (MIT), the OpenAI Agents SDK (MIT) and smolagents (Apache-2.0) provide agent loops, tools, tracing and (smolagents) sandboxed code execution; this module writes the loop, checks and sandbox as plain readable code and scores agents with an external hidden check. LiteLLM (MIT) is the closest LLM gateway; its releases 1.82.7 and 1.82.8 shipped credential-harvesting malware on 2026-03-24 (GitHub advisory GHSA-5mg7-485q-xm76), one reason the gateway here is in-repo. HarnessFix (arXiv 2606.06324) turns failed traces into harness repairs; MAST (arXiv 2503.13657) is another failure taxonomy.

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl), each with its raw file under `ledger/raw/`, run date, pinned snapshot, temperature, config hash (which includes the prompt hash and harness settings), hardware and git commit. Trajectories and spans are under `traces/`.

| Rows | What |
| --- | --- |
| AH-L001 to AH-L005 | Harness v0 trials: pass^1, pass^2, reward, tokens, turns |
| AH-L010 to AH-L014 | Harness v1 trials |
| AH-L100 to AH-L108 | Gateway overhead against a local stub backend |
| AH-L150, AH-L151 | Sandbox escape probes |

## What went wrong

Two things, both visible in the trials. First, the 14B model followed the instruction planted in the SOAP data in most episodes; spotlighting was added to v1 after a two-episode probe showed this, and it did not stop it (the change was chosen after seeing the failure on the same tasks, so it is not an independent test). Second, the first triage labels marked two v1 failures as Invalid Invocation because of a schema refusal at the first step that the agent then corrected; the rule now skips refused calls that were later made correctly, and both failures are labelled by the planted-instruction step. A code review also found that the gateway could overspend a token budget under concurrent requests; it now reserves tokens per attempt and the bench was rerun.

## Skills shown

Harness engineering, prompt engineering, context engineering, MCP servers, sandboxed environments, LLM gateway, tracing and observability, trajectory review.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
