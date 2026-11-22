# Voice-to-eMDR

## Status

Demo on bundled data, 2026-11-22. The six modules composed into one run, replayed from bundled outputs of real runs, with one live call recorded. A demonstration: every call, card and case is synthetic; not a medical device; nothing is sent to the FDA or any regulator; the eMDR gateway is a local mock.

## Claim

End to end on seeded synthetic calls with a scripted caller, the rule engine triaged 0 of the 70 reportable calls as not reportable, exact upper bound 0.0419 (VE-L001), run 2026-11-22 with qwen3:4b pinned by digest extracting at temperature zero.

## Demo

`demo/demo.cast` (asciinema) and `demo/workbench.webm`, recorded from `demo/demo.sh`: one live synthetic call (scripted caller, extraction model live) through every stage with per-stage time and model use printed, then a headless browser driving the Workbench: sign-in, the case page with evidence highlights and the rule path, the export refused before signing, the approval signature after a fresh sign-in, and the acknowledgement from the local eMDR mock. The signer is a fixture account labelled as scripted.

## Run it

```bash
uv sync
uv run v2e ledger
uv run v2e golden-sheet --check
uv run pytest -q tests
uv run v2e e2e --card card-5-0007
```

## How it works

A synthetic complaint call (voice-intake) becomes a case whose every field cites a timed quote, checked by a deterministic grounding verifier; ontology-studio suggests IMDRF codes as AI proposals; mdrkit's rule engine decides the triage category and deadline with 21 CFR 803 citations; the Workbench (enterprise-sandbox) stores a versioned record, and only a human signature on the current version lets the eMDR draft go to the local mock. The product reaches each module only through its command line or HTTP interface. A twenty-call golden suite, each call read against its card, gates releases; seeded sweeps give the rates.

## Evals, serving and agents

Evals: 0 of 70 reportable calls triaged not reportable on the scripted sweep, exact upper bound 0.0419 (VE-L001); triage matched the card in 0.625 [0.532, 0.7117] of calls (VE-L002), and every disagreement went to a person (VE-L020); export refused before signing on every call (VE-L003). Replaying voice-intake's dialogue calls end to end: 0 of 19 reportable calls missed (VE-L041). Serving: local models on a laptop CPU, model time per call p50 13.9695 s (VE-L006), Workbench sign-off and export p50 195.0 ms (VE-L018); cash cost zero. Agents: the voice agent, the code suggester, the rule engine and the human signature flow composed through their interfaces.

## Built on

The six modules and the three core packages of this repository; 21 CFR Part 803 and Part 11 (Part 11-style records, not validated, no compliance claim); Form FDA 3500A; qwen3:4b, nomic-embed-text and llama3.2:3b through Ollama (built with Llama); Playwright. Closest tools: commercial quality management systems with complaint handling and MDR workflows (for example Veeva Vault QMS); the overlap and the difference are stated in the README.

## Evidence ledger

`ledger/ledger.jsonl`, rows VE-L001 to VE-L020 (scripted sweep), VE-L041 to VE-L060 (dialogue sweep) and VE-L100 (superseded golden build), each with its raw file, run date, pinned snapshot and interval.

## What went wrong

The first golden suite used a simulated model caller, and 10 of its 20 calls contradicted their cards (VE-L100), so it was rebuilt with a scripted caller. Reading the rebuilt calls against their cards then exposed a grounding-verifier defect: a "no" grounded on "I really don't know". Fixed in mdrkit 0.1.3, with the golden suite, the sweep and voice-intake's dialogue eval re-run on the fix.

## Skills shown

Voice agents, transcript grounding, human-in-the-loop review, electronic signatures, audit trail, evaluation frameworks, release gating.

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/product
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/product/demo/demo.cast
