# Citations: enterprise-sandbox

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules. Governance sources (ISO catalogue pages and public summaries) are listed in the root file under "Governance".

## Prior art and closest tools

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Mehta et al., "EnterpriseBench Corecraft: Training Generalizable Agents on High-Fidelity RL Environments" (arXiv 2602.16179, CC BY 4.0) | https://arxiv.org/abs/2602.16179 | 2026-11-20 | A simulated enterprise (customer support) used as an RL environment, scored with expert rubrics; prior art for an enterprise RL environment |
| Arora et al., "Beyond Static Evaluation: Building Simulation Environments for Scalable Agentic Reinforcement Learning" (arXiv 2607.05773, CC BY-NC-ND 4.0) | https://arxiv.org/abs/2607.05773 | 2026-11-20 | AgenticAI-Supervisor: internal state validation used against reward hacking (abstract only; no figures cited) |
| Pysklo, Zhuravel and Watson, "Agent-Diff: Benchmarking LLM Agents on Enterprise API Tasks via Code Execution with State-Diff-Based Evaluation" (arXiv 2602.11224); repository agent-diff-bench/agent-diff (MIT) | https://arxiv.org/abs/2602.11224 ; https://github.com/agent-diff-bench/agent-diff | 2026-11-20 | State-diff contracts over containerised enterprise API replicas: the closest prior art to the closed-world state diff |
| Guo et al., "MCP-AgentBench: Evaluating Real-World Language Agent Performance with MCP-Mediated Tools" (arXiv 2509.09734) | https://arxiv.org/abs/2509.09734 | 2026-11-20 | MCP tool-use testbed whose evaluator is an LLM judge; contrast with programmatic verifiers here |
| Yao et al., "tau-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains" (arXiv 2406.12045); repositories sierra-research/tau-bench and tau2-bench (MIT) | https://arxiv.org/abs/2406.12045 | 2026-11-20 | End-state database comparison as the success test, described there as necessary but not sufficient: the reason for a separate hidden check; pass^k definition |
| Debenedetti et al., "AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents" (arXiv 2406.13352); repository ethz-spylab/agentdojo (MIT) | https://arxiv.org/abs/2406.13352 | 2026-11-20 | Prompt-injection test cases over tool outputs; the planted instruction in the SOAP task is a much smaller version of this idea |
| OpenEnv, repository openenv/OpenEnv (formerly meta-pytorch/OpenEnv), BSD-3-Clause; PyPI `openenv` 0.14.0 | https://github.com/openenv/OpenEnv ; https://pypi.org/pypi/openenv/json | 2026-11-20 | Environment interface (reset, step, state property; Pydantic action, observation and state; HTTP and WebSocket server). Adapter deferred: see DECISIONS.md |
| TRL documentation v1.18.2: OpenEnv integration and GRPO trainer | https://huggingface.co/docs/trl/openenv ; https://huggingface.co/docs/trl/grpo_trainer | 2026-11-20 | `environment_factory` contract; advice that a reward which a capable model cannot raise above a random baseline needs fixing |
| Prime Intellect Verifiers, repository PrimeIntellect-ai/verifiers (MIT), PyPI 0.4.1 | https://github.com/PrimeIntellect-ai/verifiers | 2026-11-20 | Environment and eval library with isolated grading on private test assets, similar in spirit to the hidden check |

## Protocols

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| OpenID Connect Core 1.0 incorporating errata set 2 | https://openid.net/specs/openid-connect-core-1_0.html | 2026-11-21 | Authorization code flow, ID token claims (`auth_time`, `nonce`), `prompt=login` and `max_age` used to force re-authentication before signing |
| RFC 7636, Proof Key for Code Exchange (PKCE) | https://www.rfc-editor.org/rfc/rfc7636.txt | 2026-11-21 | `code_verifier`, `code_challenge`, method S256 in the sandbox provider and the Workbench |
| RFC 7519, JSON Web Token | https://www.rfc-editor.org/rfc/rfc7519.txt | 2026-11-21 | Registered claims (`iss`, `aud`, `exp`, `iat`) in the RS256 ID tokens |
| Model Context Protocol specification, version 2026-07-28 | https://modelcontextprotocol.io/specification | 2026-11-20 | MCP tools served per episode by `sandbox-mcp` (MCP Python SDK 2.3.0) |

## Data and formats

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| FDA, MDR Data Files | https://www.fda.gov/medical-devices/medical-device-reporting-mdr-how-report-medical-device-problems/mdr-data-files | 2026-11-20 | Layout of the MAUDE files that the synthetic feed drop imitates (pipe-delimited base, add and change files) |
| openFDA, Device Adverse Event field definitions | https://open.fda.gov/fields/deviceevent.yaml | 2026-11-20 | Field names imitated by the synthetic REST service |

## Software and images

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| FastAPI (MIT), uvicorn (BSD-3-Clause), httpx (BSD-3-Clause), PyJWT (MIT), lxml (BSD-3-Clause), itsdangerous (BSD), python-multipart (Apache-2.0), psycopg (LGPL-3.0-only), on PyPI | https://pypi.org/pypi/fastapi/json ; https://pypi.org/pypi/uvicorn/json ; https://pypi.org/pypi/httpx/json ; https://pypi.org/pypi/pyjwt/json ; https://pypi.org/pypi/lxml/json ; https://pypi.org/pypi/itsdangerous/json ; https://pypi.org/pypi/python-multipart/json ; https://pypi.org/pypi/psycopg/json | 2026-11-21 | Licences of the libraries this module depends on (all permit use with AGPL-3.0-or-later code; psycopg is used unmodified as a library) |
| Docker Hub, `library/python` tag 3.12-slim | https://hub.docker.com/v2/repositories/library/python/tags/3.12-slim | 2026-11-21 | Image digest sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b pinned in `docker/Dockerfile` |
| atmoz/sftp, repository and Docker Hub tags (MIT) | https://github.com/atmoz/sftp ; https://hub.docker.com/v2/repositories/atmoz/sftp/tags?page_size=6 | 2026-11-20 | `user::uid` syntax with key-only login; `alpine` digest pinned in `compose.yaml` |
| Docker Hub, `library/postgres` tag 16-alpine | https://hub.docker.com/v2/repositories/library/postgres/tags/16-alpine | 2026-11-21 | The tag exists; it now lists a newer digest than the one recordkit and `compose.yaml` pin (taken from the registry on 2026-11-20). Pulls use the pinned digest, so the tag moving does not change the image |

## Not verified

- The Agent-Diff KDD 2026 DOI given in its README.
- The MCP-AgentBench code repository and its licence.
- Any figure inside the papers above beyond their abstracts; no figure from them is quoted here.
