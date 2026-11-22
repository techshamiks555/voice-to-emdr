# Release Gate

## Status

Runnable, 2026-11-22. Part of the Voice-to-eMDR demonstration: not a medical device; nothing is sent to any regulator.

## Claim

On frozen ontology-studio search scores, the gate caught a planted 2% net drop in recall@5 in 0.775 [0.7108, 0.8309] of 200 seeded trials while falsely blocking 0.01 [0.0012, 0.0357] of 200 no-effect changes (RG-L002, RG-L009), run 2026-11-21 with deterministic code (no model).

## Demo

`demo/demo.cast` (asciinema), recorded from `demo/demo.sh`: the three frozen demo decisions replayed (a clean change passes, a seeded search regression and a change with missing governance evidence are blocked), a short gate validation run and the canary demo, in which a faulty candidate is rolled back and a healthy one stops at awaiting approval.

## Run it

```bash
uv sync
uv run gate replay cases/demo-clean
uv run gate replay cases/demo-regression
uv run gate replay cases/demo-missing-evidence
uv run gate validate --trials 20 --out .runtime/validation.jsonl
uv run gate canary-demo --out .runtime/canary.jsonl
uv run gate ledger
```

## How it works

Every module publishes an eval manifest naming its per-item scores, required metadata and gate rules. The gate compares candidate and baseline item by item at two git revisions and blocks on a paired regression (bootstrap or betting e-process), missing metadata, a zero-tolerance miss, an SLO breach or a failed governance check, failing closed on missing evidence. Decisions replay offline from frozen cases. Bundles hash every artifact; promotion and rollback are recordkit exports that need a human signature; a canary rolls back on an anytime-valid test.

## Evals, serving and agents

Evals: planted drops of one, two and five percent of the questions caught in 0.26 (RG-L001), 0.775 (RG-L002) and 1.0 (RG-L003) of trials; no-effect changes falsely blocked in 0.01 [0.0012, 0.0357] (RG-L009). Serving: a faulty canary rolled back after 22 candidate requests (RG-L050); a healthy one stopped at awaiting approval (RG-L051). Agents: agent and sandbox suites gate harness changes.

## Built on

Paired bootstrap and always-valid sequential tests; loopkit and recordkit; the GitHub Actions composite format. Closest tools: promptfoo and DeepEval (threshold gates for LLM evals), Argo Rollouts and Flagger (metric-driven canaries), MLflow model registry, SLSA provenance.

## Evidence ledger

`ledger/ledger.jsonl`: RG-L001 to RG-L009 (gate validation), RG-L050 and RG-L051 (canary).

## What went wrong

The first validation planted one-directional drops, which a paired bootstrap always catches; planted drops now carry the same random noise as clean changes, and detection of the smallest drop fell to 0.26 (RG-L001).

## Skills shown

Release gating, canary deployment, reproducibility, evaluation frameworks, audit trail, electronic signatures, human-in-the-loop review.

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/release-gate
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/release-gate/demo/demo.cast
