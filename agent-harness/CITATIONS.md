# Citations: agent-harness

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules; tau-bench's pass^k and the MCP specification are listed under enterprise-sandbox and ontology-studio.

## Methods

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Yao et al., "ReAct: Synergizing Reasoning and Acting in Language Models" (arXiv 2210.03629) | https://arxiv.org/abs/2210.03629 | 2026-11-21 | The interleaved reasoning, action and observation loop this module writes as plain code |
| Barke et al., "AgentRx: Diagnosing AI Agent Failures from Execution Trajectories" (arXiv 2602.02475, CC BY 4.0); repository microsoft/AgentRx (MIT) | https://arxiv.org/abs/2602.02475 ; https://github.com/microsoft/AgentRx | 2026-11-21 | The nine failure categories used verbatim by `triage.py`, and the order: constraint checks into a validation log, then one category for the critical step (AgentRx uses an LLM judge for that step; this module maps rules) |
| Cemri et al., "Why Do Multi-Agent LLM Systems Fail?" (MAST, arXiv 2503.13657) | https://arxiv.org/abs/2503.13657 | 2026-11-21 | Related failure taxonomy for multi-agent systems (not used for labels) |
| Chen et al., "From Failed Trajectories to Reliable LLM Agents: Diagnosing and Repairing Harness Flaws" (HarnessFix, arXiv 2606.06324, CC BY 4.0) | https://arxiv.org/abs/2606.06324 | 2026-11-21 | Prior art for turning trace evidence into scoped harness changes validated before acceptance |
| Hines et al., "Defending Against Indirect Prompt Injection Attacks With Spotlighting" (arXiv 2403.14720) | https://arxiv.org/abs/2403.14720 | 2026-11-21 | Spotlighting: transforming or delimiting untrusted input so the model can tell it from instructions; harness v1 delimits tool output |
| Strumbelj and Kononenko (2010), "An Efficient Explanation of Individual Classifications using Game Theory", JMLR 11 | https://jmlr.org/papers/v11/strumbelj10a.html | 2026-11-21 | Sampling-based approximation of Shapley values (context P&L) |
| Cohen-Wang et al., "ContextCite: Attributing Model Generation to Context" (arXiv 2409.00729; MIT code) | https://arxiv.org/abs/2409.00729 | 2026-11-21 | Prior art for context attribution through ablations |

## Protocols and runtime

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| OpenTelemetry GenAI semantic conventions, repository open-telemetry/semantic-conventions-genai at commit 9f72b7f2ad759d49e61304dc4649ce2e68d29716 (Development status) | https://github.com/open-telemetry/semantic-conventions-genai | 2026-11-21 | Span names `{operation} {model}` and `execute_tool {tool}`; attributes `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.*`, `gen_ai.tool.name`, `gen_ai.tool.call.id` |
| Podman 3.4.4 `podman run` documentation | https://docs.podman.io/en/v3.4.4/markdown/podman-run.1.html | 2026-11-21 | `--network none`, `--read-only`, `--cap-drop`, `--security-opt no-new-privileges`, `--pids-limit`, `--memory`; the default seccomp profile applies unless overridden |
| Ollama OpenAI compatibility (v0.32.1 docs) | https://docs.ollama.com/api/openai-compatibility | 2026-11-21 | `/v1/chat/completions` fields supported by the local model server behind the gateway |

## Closest tools

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| LangGraph (MIT), PyPI 1.2.24 | https://github.com/langchain-ai/langgraph | 2026-11-21 | Graph-based agent orchestration with state and checkpoints |
| OpenAI Agents SDK (MIT), PyPI `openai-agents` 0.25.0 | https://github.com/openai/openai-agents-python | 2026-11-21 | Agent loop, tools, handoffs, guardrails and tracing in one SDK |
| smolagents (Apache-2.0), PyPI 1.26.0 | https://github.com/huggingface/smolagents | 2026-11-21 | Small ReAct-style loop with code-writing agents and sandboxed executors |
| LiteLLM (MIT outside `litellm/enterprise/`), PyPI 1.110.2; GitHub advisory GHSA-5mg7-485q-xm76; project post of 2026-03-24 | https://github.com/BerriAI/litellm ; https://github.com/advisories/GHSA-5mg7-485q-xm76 ; https://docs.litellm.ai/blog/security-update-march-2026 | 2026-11-21 | The closest third-party gateway; versions 1.82.7 and 1.82.8 were published with credential-harvesting malware on 2026-03-24 (why this module's gateway is in-repo) |
