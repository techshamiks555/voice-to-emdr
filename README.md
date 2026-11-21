# Voice-to-eMDR

A regulatory intake and triage prototype for medical-device complaints, built from six self-contained modules and three core packages. The LLM proposes, deterministic code decides, a human signs.

**Status of the product: Design (not built)** (last updated 2026-11-21). Module labels are in the table below; each is set by evidence.

This is a demonstration. It is not a medical device, it is not a regulatory submission tool, and it is not fit for real adverse-event reporting. Nothing is sent to the FDA or any other regulator: the eMDR gateway is a local mock. All data is public-domain, openly licensed or synthetic, and synthetic data is labelled as synthetic.

## The product

A caller reports a device problem by voice. The agent asks follow-up questions chosen by a deterministic planner, fills a Form 3500A-shaped case record in which every field cites a timed quote from the transcript, and triages reportability under 21 CFR 803 with a rule engine that cites the paragraph behind each decision. A human reviewer checks the evidence and signs the exact record version before a mock eMDR is built.

Product folder: [`product/`](product/). Not built yet: it is composed after the six modules close.

## Modules

| Module | What it covers | Status |
| --- | --- | --- |
| [Ontology Studio](ontology-studio/) | Build, edit and search the device-problem ontology: SKOS, OWL, SHACL, SPARQL; RAG, GraphRAG, HyperGraphRAG. LLM-routed retrieval recall@5 0.5641 [0.5256, 0.6026] on 624 questions (OS-L020); all 21 seeded invalid changes rejected (OS-L001) | Runnable |
| [Fine-Tune and Eval](finetune-eval/) | Judge validation, preference-data audit, LoRA/QLoRA, DPO, GRPO, CAFT, serving Pareto | Design (not built) |
| [Agent Harness](agent-harness/) | ReAct loop, prompt and context engineering, MCP, sandboxing, gateway, failure triage | Design (not built) |
| [Enterprise Sandbox](enterprise-sandbox/) | Synthetic legacy enterprise (SOAP drift, broken REST cursor, file deltas, undocumented database, OIDC), Quality Workbench with fail-closed export, RL environment with a training verifier and a stricter hidden check, governance aligned with ISO/IEC 42001 (self-assessed). Reward hack RH-001 patched: the naive policy's SOAP reward fell to 0.4778 [0.2518, 0.7518] (ES-L016) | Demo on bundled data |
| [Voice Intake](voice-intake/) | Speech-to-text, text-to-speech, follow-up questioning, transcript grounding | Design (not built) |
| [Release Gate](release-gate/) | Eval-manifest gate with paired tests, metadata, zero-miss, SLO and governance rules; replayable decisions; hashed bundles; canary with automatic rollback; signed promotion. A planted 2% recall drop caught in 0.8 [0.7378, 0.8531] of trials with 0.015 [0.0031, 0.0432] false blocks (RG-L002, RG-L009) | Runnable |

Core packages in [`packages/`](packages/): `loopkit` (statistics, ledger, cached model client, traces), `mdrkit` (case model, grounding, 803 rules and triage, follow-up planner, data tools), `recordkit` (Part 11-style records: versions, append-only audit trail, e-signatures, write-once artifacts). Part 11-style means modeled on 21 CFR 11.10(e), 11.50 and 11.70; the records layer is not validated and makes no compliance claim.

## Governance

Governance evidence lives in [`enterprise-sandbox/governance/`](enterprise-sandbox/governance/), aligned with ISO/IEC 42001, self-assessed; it is not certified. In place: policy, scope, roles, objectives, risk criteria and impact assessment (drafts awaiting owner approval), a risk register, a control map over clauses 4-10 and Annex A objectives A.2-A.10 (identifiers only, not checked against the standard text), an incident log (one closed verifier failure), and `make aims-check`, which fails on missing or stale evidence and writes a draft Statement of Applicability.

## Status labels

Every module carries one of three labels: **Runnable**, **Demo on bundled data**, or **Design (not built)**. A label is set by evidence at close-out. Every published number cites a ledger row with its raw result file, run date, model snapshot and interval.

## Commands

See the [Makefile](Makefile): `make setup`, `make test`, `make verify`, `make split-check`. Targets for later phases report "not built yet" until their phase lands.

## Authorship

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
