# Voice-to-eMDR

A regulatory intake and triage prototype for medical-device complaints, built from six self-contained modules and three core packages. The LLM proposes, deterministic code decides, a human signs.

**Status of the product: Demo on bundled data** (last updated 2026-11-22). Module labels are in the table below; each is set by evidence.

This is a demonstration. It is not a medical device, it is not a regulatory submission tool, and it is not fit for real adverse-event reporting. Nothing is sent to the FDA or any other regulator: the eMDR gateway is a local mock. All data is public-domain, openly licensed or synthetic, and synthetic data is labelled as synthetic.

## The product

A caller reports a device problem by voice. The agent asks follow-up questions chosen by a deterministic planner, fills a Form 3500A-shaped case record in which every field cites a timed quote from the transcript, and triages reportability under 21 CFR 803 with a rule engine that cites the paragraph behind each decision. A human reviewer checks the evidence and signs the exact record version before a mock eMDR is built.

Product folder: [`product/`](product/). End to end on seeded synthetic calls with a scripted caller, the rule engine triaged 0 of the 70 reportable calls as not reportable, exact upper bound 0.0419 (VE-L001), and every export before the reviewer's signature was refused (VE-L003). `make e2e` replays one call through every stage from the committed caches; the recorded live run and the Workbench walk-through are in `product/demo/`.

## How it works

Diagrams are generated from code by `make diagrams` (the decision tree from the rule engine's own rule table); CI fails when they are stale.

**Business view.** Only a person can sign; an emergency leaves the flow at once.

<!-- diagram:business-view:start -->
```mermaid
flowchart LR
  caller(["Caller reports a device problem (synthetic in this build)"])
  intake["AI intake asks the planner's follow-up questions; identifiers read back"]
  facts["Facts drafted with proof: each field cites the caller's words and times"]
  rules["Rules decide urgency and deadline (rule-derived)"]
  review{{"A person reviews and signs"}}
  emdr[("eMDR draft to a local mock gateway only")]
  sos(["Emergency: caller told to contact local emergency services"])
  caller --> intake --> facts --> rules --> review --> emdr
  intake -. ongoing emergency .-> sos
  classDef ai fill:#dbeafe,stroke:#1d4ed8
  classDef human fill:#1f2937,color:#ffffff
  class intake,facts ai
  class review human
```
<!-- diagram:business-view:end -->

**Logical flow.** The model extracts and suggests; it never decides reportability.

<!-- diagram:logical-flow:start -->
```mermaid
flowchart TD
  start(["Call starts"]) --> disc["Fixed disclaimer: demonstration, nothing goes to the FDA"]
  disc --> q1["First planner question: Is anyone in danger or having a medical emergency right now?"]
  q1 --> ans["Caller answers"]
  ans --> guard{"Distress-phrase guard"}
  guard -- "emergency" --> esc(["Fixed escalation script; intake ends"])
  guard -- "advice asked" --> noadv["Fixed no-advice reply"] --> extract
  guard -- "otherwise" --> extract["LLM extracts the asked fact with a verbatim quote"]
  extract --> ground{"Grounding check: quote in the caller's words, times match"}
  ground -- "fails" --> unsup["Field marked unsupported (asked again at most twice)"] --> plan
  ground -- "passes" --> plan{"Planner: decision facts still missing?"}
  plan -- "yes (21 facts in priority order)" --> ans
  plan -- "no" --> codes["Code suggestions (ontology); invalid codes rejected"]
  codes --> tri{"Rule engine: category and deadline"}
  tri --> c_emergency_now["emergency_now"]
  tri --> c_five_day_review["five_day_review"]
  tri --> c_needs_human["needs_human"]
  tri --> c_not_reportable["not_reportable"]
  tri --> c_thirty_day["thirty_day"]
  c_five_day_review --> wb["Workbench: reviewer checks evidence, edits with a reason"]
  c_thirty_day --> wb
  c_needs_human --> wb
  c_not_reportable --> wb
  wb --> lower{"Lowering an outcome?"}
  lower -- "yes" --> second["Written rationale and a second signature"] --> sign
  lower -- "no" --> sign["E-signature bound to the exact record version"]
  sign --> build["Build and validate the eMDR (reportable outcomes only)"] --> ack(["Local mock gateway acknowledges"])
  classDef ai fill:#dbeafe,stroke:#1d4ed8
  classDef human fill:#1f2937,color:#ffffff
  class extract,codes ai
  class wb,sign,second human
```
<!-- diagram:logical-flow:end -->

**Data flow.** One local call path, one system of record, a release gate above both. S3 Object Lock is the production mapping for the write-once store and is not deployed.

<!-- diagram:data-flow:start -->
```mermaid
flowchart LR
  subgraph offline[Build, evaluation and release, offline]
    data[("Pinned public data: openFDA, eCFR, MT-Bench; GMDN stripped, PII scrubbed")]
    onto["ontology-studio: signed ontology releases"]
    fe["finetune-eval: judge validation, coding evals, training scripts"]
    ah["agent-harness: ReAct loop, MCP host, locked sandbox, LLM gateway; trials on sandbox tasks, not in the call path"]
    gate{{"release-gate: paired tests, golden suite, SLOs, aims check, approver signs"}}
    data --> onto
    data --> fe
    onto --> gate
    fe --> gate
    ah --> gate
  end
  subgraph online[One call, local only]
    vi["voice-intake: fixed texts, planner, local-model extraction; Piper TTS and faster-whisper STT in the audio loop"]
    sug["ontology-studio: code suggestions as AI proposals"]
    mdr["mdrkit: grounding, 803 rules, triage and deadline"]
    wb["enterprise-sandbox Workbench: reviewer signs"]
    mock[("eMDR gateway mock")]
    vi --> sug
    sug --> mdr
    mdr --> wb
    wb --> mock
  end
  subgraph records[Systems of record]
    rk[("recordkit on PostgreSQL: versions, hash-chained audit, e-signatures")]
    worm[("Write-once artifact store: audio, transcripts, eMDR XML, acks")]
    s3[("S3 Object Lock: production mapping, not deployed")]
    legacy[("Legacy systems: SOAP, REST, SFTP feed, quality DB, OIDC")]
  end
  fda(["FDA: not connected"])
  onto -. pinned release .-> sug
  wb --> rk
  wb --> worm
  worm -.-> s3
  wb -. sign-in .-> legacy
  ah --> legacy
  gate -. promote or roll back .-> online
  mock -. never sent .-x fda
```
<!-- diagram:data-flow:end -->

**21 CFR 803 decision tree (rule-derived).** Generated from `mdrkit.rules.rule_table()`; each node cites its paragraph. Order of checks follows the engine: emergency, conflicts, reportable-event tests, then the 5-day and 30-day split; uncertainty routes to a person.

<!-- diagram:decision-tree:start -->
```mermaid
flowchart TD
  R0["R0: Caller describes an ongoing emergency<br/><i>Intake safety policy (not a Part 803 category)</i>"]
  R0 -- "yes" --> E(["emergency_now"])
  R0 -- "no" --> H3["H3: Decision facts conflict<br/><i>Recall-first policy: conflicts go to a human</i>"]
  H3 -- "conflict" --> NH(["needs_human"])
  H3 -- "no conflict" --> R1["R1: Device may have caused or contributed to a death<br/><i>21 CFR 803.50(a)(1); 803.3(c); 803.3(o)(2)(i)</i>"]
  R1 -- "no" --> R2a["R2a: Serious injury: life-threatening<br/><i>21 CFR 803.50(a)(1); 803.3(w)(1)</i>"]
  R2a -- "no" --> R2b["R2b: Serious injury: permanent impairment or damage<br/><i>21 CFR 803.50(a)(1); 803.3(w)(2)</i>"]
  R2b -- "no" --> R2c["R2c: Serious injury: intervention needed to preclude permanent impairment<br/><i>21 CFR 803.50(a)(1); 803.3(w)(3)</i>"]
  R2c -- "no" --> R3["R3: Malfunction likely to cause or contribute to death or serious injury if it recurred (device-risk table)<br/><i>21 CFR 803.50(a)(2); 803.3(k); 803.3(o)(2)(ii)</i>"]
  R3 -- "risk unknown" --> H2["H2: Malfunction risk for this device is unknown in the device-risk table<br/><i>21 CFR 803.50(a)(2) needs a likelihood judgment; a human decides</i>"] --> NH
  R3 -- "no, all facts known" --> R6["R6: All decision facts known and none meets the reportable-event definition<br/><i>21 CFR 803.3(o)(2) not met; basis kept in the MDR file under 803.20(c)(2) and 803.18</i>"] --> NR(["not_reportable"])
  R3 -- "facts missing" --> H1["H1: Decision facts missing or unsupported<br/><i>Recall-first policy: uncertainty goes to a human</i>"] --> NH
  REP{"Reportable"}
  R1 -- "yes" --> REP
  R2a -- "yes" --> REP
  R2b -- "yes" --> REP
  R2c -- "yes" --> REP
  R3 -- "yes" --> REP
  REP --> R4a["R4a: Remedial action recorded to prevent unreasonable risk of substantial harm<br/><i>21 CFR 803.53(a); 803.10(c)(2)(i)</i>"]
  R4a -- "yes" --> FIVE(["five_day_review"])
  R4a -- "no" --> R4b["R4b: FDA written request for 5-day reports<br/><i>21 CFR 803.53(b); 803.10(c)(2)(ii)</i>"]
  R4b -- "yes" --> FIVE
  R4b -- "status unknown" --> H5["H5: Remedial-action status unknown for a reportable event (a 5-day report may apply)<br/><i>21 CFR 803.53(a)</i>"] --> NH
  R4b -- "no" --> R5["R5: Reportable event without a 5-day trigger<br/><i>21 CFR 803.50(a); 803.10(c)(1)</i>"] --> THIRTY(["thirty_day"])
  LLM["Model reading of the case"] -. disagrees .-> H4["H4: The LLM's reading disagrees with the rules<br/><i>Design rule: the LLM cannot override the rule engine</i>"] --> NH
```
<!-- diagram:decision-tree:end -->

## Modules

| Module | What it covers | Status |
| --- | --- | --- |
| [Ontology Studio](ontology-studio/) | Build, edit and search the device-problem ontology: SKOS, OWL, SHACL, SPARQL; RAG, GraphRAG, HyperGraphRAG. LLM-routed retrieval recall@5 0.5641 [0.5256, 0.6026] on 624 questions (OS-L020); all 21 seeded invalid changes rejected (OS-L001) | Runnable |
| [Fine-Tune and Eval](finetune-eval/) | Judge validation against MT-Bench human votes with chance-corrected agreement, preference-data audit, coding eval with every serving configuration scored before its latency; QLoRA, DPO, GRPO and CAFT scripts (not run, no GPU). qwen3:4b as judge alpha 0.3791 [0.2165, 0.5241] (FE-L007); qwen3:4b structured coding gain over retrieval 0.1122 [0.0286, 0.2] (FE-L126) at p50 990.3 ms (FE-L127) | Runnable |
| [Agent Harness](agent-harness/) | Plain-code ReAct loop with pre-call checks and spotlighted tool output, MCP host, OpenAI-compatible gateway, locked tool sandbox, AgentRx-category triage. All 12 escape probes blocked, 1.0 [0.7791, 1.0] (AH-L150); the local 14B agent passed one of four sandbox trials (AH-L001) | Demo on bundled data |
| [Enterprise Sandbox](enterprise-sandbox/) | Synthetic legacy enterprise (SOAP drift, broken REST cursor, file deltas, undocumented database, OIDC), Quality Workbench with fail-closed export, RL environment with a training verifier and a stricter hidden check, governance aligned with ISO/IEC 42001 (self-assessed). Reward hack RH-001 patched: the naive policy's SOAP reward fell to 0.4778 [0.2518, 0.7518] (ES-L016) | Demo on bundled data |
| [Voice Intake](voice-intake/) | Fixed-words call loop with planner-driven questions, schema-constrained extraction grounded against transcript and word timings, Piper speech, faster-whisper transcription with word timestamps, simulated-caller dialogue eval. Critical facts captured on 30 synthetic calls 0.7415 [0.6376, 0.8311] (VI-L001); 0 of 694 agent utterances outside the fixed texts (VI-L005); the simulated caller left its card in 20 of 30 calls (VI-L014), so capture is a lower bound | Demo on bundled data |
| [Release Gate](release-gate/) | Eval-manifest gate with paired tests, metadata, zero-miss, SLO and governance rules; replayable decisions; hashed bundles; canary with automatic rollback; signed promotion. A planted 2% recall drop caught in 0.775 [0.7108, 0.8309] of trials with 0.01 [0.0012, 0.0357] false blocks (RG-L002, RG-L009) | Runnable |

Core packages in [`packages/`](packages/): `loopkit` (statistics, ledger, cached model client, traces), `mdrkit` (case model, grounding, 803 rules and triage, follow-up planner, data tools), `recordkit` (Part 11-style records: versions, append-only audit trail, e-signatures, write-once artifacts). Part 11-style means modeled on 21 CFR 11.10(e), 11.50 and 11.70; the records layer is not validated and makes no compliance claim.

## Governance

Governance evidence lives in [`enterprise-sandbox/governance/`](enterprise-sandbox/governance/), aligned with ISO/IEC 42001, self-assessed; it is not certified. In place: policy, scope, roles, objectives, risk criteria and impact assessment (drafts awaiting owner approval), a risk register, a control map over clauses 4-10 and Annex A objectives A.2-A.10 (identifiers only, not checked against the standard text), an incident log (closed verifier failures and a closed gate failure, each with its corrective action and closing commit), and `make aims-check`, which fails on missing or stale evidence and writes a draft Statement of Applicability.

## Status labels

Every module carries one of three labels: **Runnable**, **Demo on bundled data**, or **Design (not built)**. A label is set by evidence at close-out. Every published number cites a ledger row with its raw result file, run date, model snapshot and interval.

## Commands

See the [Makefile](Makefile): `make setup`, `make test`, `make verify`, `make split-check`, `make e2e`, `make ledgers`, `make claims-check`, `make aims-check`, `make audit-verify`, `make diagrams`.

## Authorship

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
