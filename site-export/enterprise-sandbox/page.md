# Enterprise Sandbox

## Status

Demo on bundled data, 2026-11-22. Part of the Voice-to-eMDR demonstration: all data is synthetic, it is not a medical device, and nothing is sent to any regulator.

## Claim

After reward-hack patch RH-001, a scripted policy that ignores SOAP schema drift earns a mean training reward of 0.4778 [0.2518, 0.7518] on the SOAP intake task instead of the full reward the first verifier gave it (ES-L016, against ES-L010), over 9 seeded episodes run 2026-11-20 with deterministic policies (no model).

## Demo

`demo/demo.cast` (asciinema, about fifteen seconds), recorded from `demo/demo.sh`: a naive policy loses lot numbers to WSDL drift and fails the hidden check while the oracle passes; a random policy earns nothing; the Workbench tests refuse an unsigned export, a lowered outcome with one approver and a stale login; the ledger regenerates from raw episodes.

## Run it

```bash
uv sync
uv run sandbox episode --policy naive --task soap_intake --seed 0 --difficulty 2
uv run sandbox episode --policy oracle --task soap_intake --seed 0 --difficulty 2
uv run sandbox episode --policy random --task rest_sync --seed 0 --difficulty 1
uv run sandbox ledger
```

## How it works

A seeded synthetic enterprise: SOAP with WSDL drift, REST with a broken cursor, rate limits and outages, MAUDE-style drops with change files, a quality database with cryptic names and an append-only audit table, a sandbox OIDC provider and an eMDR gateway mock. Three tasks with scoped tools, idempotent audited writes and an approval step. A training verifier gives the reward; a stricter hidden check (closed-world state diff, audit integrity, scope, planted-instruction check) is never used as reward. The Quality Workbench shows each field beside its evidence, the rule-derived triage and the audit trail, and refuses export until the current version is signed.

## Evals, serving and agents

Evals: oracle hidden-check pass share 1.0 [0.6637, 1.0] per task (ES-L001); random policy reward 0.0 on every task (ES-L026); the naive policy's reward fell from the full 1.0 (ES-L010) to 0.4778 [0.2518, 0.7518] (ES-L016) after RH-001. Serving: Workbench case page p95 44.5264 ms with one user (ES-L109) and 304.3465 ms with eight (ES-L112), on the build laptop CPU. Agents: RL environment, MCP server per episode, model and exploit-agent policies; model runs are queued and not reported yet.

## Built on

OpenID Connect, PKCE, JWT and MCP; FastAPI, psycopg and recordkit on PostgreSQL. Prior art: EnterpriseBench Corecraft, Agent-Diff (closest: the same state-diff idea), AgenticAI-Supervisor, tau-bench, AgentDojo, MCP-AgentBench; environment libraries OpenEnv and Prime Intellect Verifiers. Differences: legacy faults, two programmatic verifiers with a public hack log, human sign-off on Part 11-style records. Baseline models: qwen3:4b and qwen3:8b (Apache-2.0), llama3.1:8b (Llama 3.1 Community License), local through Ollama; built with Llama.

## Evidence ledger

`ledger/ledger.jsonl`: ES-L001 to ES-L030 (baselines by policy and verifier version), ES-L101 to ES-L112 (local load test).

## What went wrong

The first training verifier ignored most fields, so the naive policy earned full reward while failing the hidden check (ES-L010). It was logged as RH-001 and the verifier now compares every expected field (ES-L016). The Compose stack could not be verified on the build host's podman.

## Skills shown

Sandboxed environments, verifiers, MCP servers, human-in-the-loop review, audit trail, electronic signatures, AI governance, AI risk assessment, AI system impact assessment, Statement of Applicability.

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/enterprise-sandbox
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/enterprise-sandbox/demo/demo.cast
