# AI system impact assessment

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed. Headings are my own.

## Intended use

Demonstrate how a voice complaint about a medical device could become a grounded, rule-triaged, human-signed draft record. Users are reviewers of a portfolio: engineers and hiring teams. The system runs locally on synthetic calls.

## Foreseeable misuse

- Treating the triage output as a real reportability decision.
- Using the agent for medical advice.
- Feeding real complaints or real patient data into it.
- Exposing it on a public endpoint or phone number.

## Affected parties

Callers (synthetic in this build), reviewers and approvers, patients described in public MAUDE narratives (already redacted by FDA), and anyone who might rely on a portfolio claim.

## Harms, most serious first

1. A reportable event is triaged as not reportable (a missed report). Mitigations: recall-first rules, needs-human routing for missing or conflicting facts, golden-suite gate with zero tolerance for missed reportable cases, human signature before any export.
2. A fabricated or misheard fact enters the record. Mitigations: grounding verifier (verbatim quote and STT timings), identifier read-back, unsupported fields reach the reviewer empty.
3. Personal data exposure. Mitigations: PII scrub before any model sees a narrative, no raw narratives in demos or pages, cached prompts stored without their text.
4. Unsafe advice to a caller. Mitigations: fixed disclaimer and escalation scripts, no-advice template, dialogue eval scoring unsafe advice.
5. Misleading published claims. Mitigations: ledger rows, claims-check, three status labels set by evidence.
6. A record leaves without a human signature, or after an unsigned edit. Mitigations: the Workbench and recordkit refuse export unless the current version carries the required signatures (enforced by database triggers), signing needs a fresh login, lowering an outcome needs a rationale and a second approver; tests prove each refusal.
7. An agent writes wrong or out-of-scope data into the quality system, or follows an instruction planted in a tool result. Mitigations: per-task tool grants, read-only database queries, idempotent writes with an audit entry each, an approval step before submission, and a hidden check that fails a run which followed the planted instruction even when its training reward is full.

## Residual risk

Pattern-based scrubbing can miss identifiers; small evaluation sets give wide intervals; local models may be weaker than production models. These stay open and are stated in the module READMEs.

## Review triggers

A new model snapshot, a new data source, a change to the rule table or device-risk table, an ontology major release, a gate failure on a reportable case, or any request to connect to an external system.
