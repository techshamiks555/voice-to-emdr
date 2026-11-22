# Voice-to-eMDR (`product/`)

**Status: Demo on bundled data** (last updated 2026-11-22). The six modules composed into one run, replayed from bundled outputs of real runs; one live call recorded.

**Claim:** End to end on seeded synthetic calls with a scripted caller, the rule engine triaged 0 of the 70 reportable calls as not reportable, exact upper bound 0.0419 (VE-L001), run 2026-11-22 with qwen3:4b pinned by digest extracting at temperature zero.

A synthetic complaint call becomes a grounded case record, a rule-derived triage with its deadline, a signed record version and an eMDR draft acknowledged by a local mock. The LLM proposes (extracted facts, code suggestions), deterministic code decides (grounding, triage, deadline), and a person signs. This is a demonstration: it is not a medical device, it is not a regulatory submission tool and it is not fit for real adverse-event reporting. Nothing is sent to the FDA or any other regulator; the eMDR gateway is a local mock. Every call, card and case here is synthetic.

## Run it

From this folder inside the umbrella repository, on a machine with `uv` and podman or Docker (the Workbench starts a throwaway PostgreSQL container). No model server, key or network is needed after `uv sync`.

<!-- quickstart:start -->
```bash
uv sync
uv run v2e ledger
uv run v2e golden-sheet --check
uv run pytest -q tests
uv run v2e e2e --card card-5-0007
```
<!-- quickstart:end -->

`v2e ledger` recomputes `ledger/ledger.jsonl` from the raw sweep files under `ledger/raw/`. `v2e golden-sheet --check` regenerates the golden review sheets from the cached calls and fails if they changed. The tests replay the golden suite and the ledger statistics. `v2e e2e` runs one golden card through every stage from the committed caches: the call (`voice call`, voice-intake), code suggestion (`onto suggest`, ontology-studio), rule-derived triage (mdrkit), then the Workbench, its sandbox OIDC provider and the eMDR gateway mock (`sandbox serve`, enterprise-sandbox) in a throwaway database: intake as an unsigned version, an export refused before signing, the scripted reviewer's signature and the export. It prints every stage with its time and model use. `make e2e` at the umbrella root does the same.

`demo/demo.cast` (asciinema) and `demo/workbench.webm` were recorded from `demo/demo.sh`: one live call (scripted caller, extraction model live) through every stage, then a headless browser driving the Workbench: sign-in, the case page with evidence and the rule path, the export refused before signing, the approval signature after a fresh sign-in, and the export to the mock. The signer is a fixture account labelled as scripted, in a throwaway database. New runs need Ollama with the pinned models: `uv run v2e golden-build --live` and `uv run v2e sweep --scripted --cards 120 --seed 21 --live`.

## How it works

- **Composition through interfaces.** The product imports only the core packages (loopkit, mdrkit, recordkit). It reaches each module through that module's command line or HTTP API, never by importing it, so the split repositories keep their contracts. Model replies are cached by the module that made the call.
- **Stages.** Call: fixed agent texts, questions from mdrkit's planner, schema-constrained extraction by qwen3:4b, every fact checked by mdrkit's grounding verifier against the transcript and word timings. Codes: ranked IMDRF Annex A suggestions from ontology-studio attached as AI proposals. Triage: mdrkit's rule engine on grounded facts only, with the remedial-action status from the enterprise context, citing the 21 CFR 803 paragraph behind each step. Review: the Workbench stores the case as an unsigned version from the intake system actor; a reviewer signs after a fresh sign-in; export of an unsigned version, of a version edited after signing, or of a case that is not reportable or needs a human is refused.
- **Golden suite.** Twenty calls chosen by kind from a benign malfunction to a death, with 5-day cases, emergencies, user error, ambiguous and unknown-risk reports. Built once live with the scripted caller (it answers from its card exactly) and cached. Each call is read against its card with a verdict in `tests/golden_review.json`; the generated sheet is [docs/golden-review.md](docs/golden-review.md). Pytest re-derives triage from each cached case and fails on a missed reportable call, an emergency without the escalation script, agent words outside the fixed texts, or a stale sheet. It is a regression gate for the release gate, never a rate.
- **Sweeps.** Rates come from seeded sweeps: cards from mdrkit's generator (`--cards 120 --seed 21`, a seed no earlier run used) with the scripted caller and the extraction model live, and voice-intake's dialogue-eval calls (`--seed 12`) replayed from its cache with the simulated model caller that run used. Every call goes through every stage, Workbench included.
- **Diagrams.** The root README's business view, logical flow, data flow and Part 803 decision tree are generated by `make diagrams` from code; the decision tree comes from the rule engine's rule table.

See [docs/design.md](docs/design.md) for budgets, rejected alternatives and risks.

## Evals, serving and agents

**Evals.**

- Scripted sweep (`--cards 120 --seed 21`), run 2026-11-22: 0 of the 70 reportable calls were triaged not reportable, exact upper bound 0.0419 (VE-L001). The triage category matched the card's in 0.625 [0.532, 0.7117] of calls (VE-L002); every disagreement sent the call to a person as needs human, 1.0 [0.9356, 1.0] of the 45 disagreements (VE-L020, a row added after the run), never to a lower category. Most come from facts the call does not collect: the agent never asks for the product code, which a real deployment would take from the system of record, so a malfunction has no device-risk lookup and goes to a person (rule H2); a decision fact the extractor missed does the same (rule H1).
- Fail-closed export on the same calls: the export before the reviewer's signature was refused on all 120, 1.0 [0.9753, 1.0] (VE-L003); after the scripted reviewer's signature the eMDR mock accepted every 30-day or 5-day case, 1.0 [0.9278, 1.0] of 40 (VE-L004), and refused every case triaged not reportable or needs human, 1.0 [0.9613, 1.0] of 76 (VE-L005). Emergency calls end at the escalation script with no report facts and count in neither row.
- Dialogue sweep, voice-intake's dialogue-eval calls replayed through every stage with the simulated model caller: 0 of the 19 reportable calls triaged not reportable, upper bound 0.1459 (VE-L041), as voice-intake measured on the same calls (VI-L010); the category matched the card's in 0.6333 [0.4386, 0.8007] (VE-L042), but only 0.1818 [0.0228, 0.5178] of the disagreements went to needs human (VE-L060). The others went to a more severe category than the card's, following harm the caller reported and its card denies (see VI-L014); the fail-closed export held on every call (VE-L043).
- Golden suite: no reportable golden call is triaged not reportable (a gate result, not a rate; see the sheet for each call's outcome and verdict).

**Serving.** Local models only, cash cost zero. On the build laptop CPU (no GPU), one call at a time: model time per call p50 13.9695 s [13.622, 14.294] and p95 21.6809 s [21.006, 22.784] (VE-L006, VE-L007), with 3384 input tokens (VE-L008) and 459 output tokens (VE-L010) per call at p50. The composition's own stages: code suggestion p50 1404.0 ms and p95 3630.05 ms (VE-L012, VE-L013, a fresh `onto suggest` process per call, embedding the narrative live); triage p95 8.0 ms (VE-L015); Workbench intake p50 67.0 ms (VE-L016); reviewer sign-in, signature and export p50 195.0 ms and p95 423.2 ms (VE-L018, VE-L019). The call stage's wall time is not reported (a cached reply takes milliseconds); speech-to-text and text-to-speech latency is measured in voice-intake. With the simulated model caller, caller and extractor together took p50 161.5985 s of model time per call (VE-L046).

**Agents.** The full intake agent with human sign-off: voice-intake's fixed-words agent and extractor, ontology-studio's code suggester, mdrkit's rules and the Workbench's signature flow, composed through their published interfaces. The AI never signs; the scripted reviewer is a fixture account labelled as scripted.

## Built on

- The six modules of this repository and the three core packages, through their interfaces (see each module's README for its sources and licences).
- Regulation and FDA sources: 21 CFR Part 803 (the rule engine's citations), 21 CFR Part 11 (the records layer is modeled on 11.10(e), 11.50 and 11.70; Part 11-style, not validated and no compliance claim), the eMDR program page and Form FDA 3500A with its instructions. Dates and links are in [CITATIONS.md](CITATIONS.md).
- Data: synthetic scenario cards from mdrkit's seeded generator; every call, transcript and case is synthetic and labelled so. The bundled outputs are the golden calls under `cache/golden/` and the raw sweep files under `ledger/raw/` (run date, pinned snapshot, config hash, hardware and git commit in each sweep's `.meta.json`, and in each golden file), with the model replies in the modules' committed caches. AGPL-3.0-or-later, like the code.
- Models: qwen3:4b (Apache-2.0) as extractor; nomic-embed-text (Apache-2.0) for code suggestion; in the dialogue sweep, llama3.2:3b (Llama 3.2 Community License) as simulated caller; all served by Ollama and pinned by digest. Built with Llama.
- Tools: Playwright for the browser walk (Apache-2.0, optional extra), asciinema for the terminal recording (GPL-3.0-or-later, a tool, not bundled).
- Closest existing tools and the overlap: commercial quality management systems handle complaint intake and MDR decisions with reportability workflows and electronic signatures, and some now show AI agents for complaint intake (for example Veeva Vault QMS). This product overlaps on the intake-to-signed-report flow and differs in being an open demonstration that cites a timed transcript quote for every field, keeps the reportability decision in deterministic rules with paragraph citations, and publishes its miss rate with an interval. Open-source voice-agent frameworks (Pipecat, LiveKit Agents) overlap only with the call stage. The production mapping of the write-once artifact store would be S3 Object Lock in compliance mode; it is not deployed.

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl), regenerated offline by `v2e ledger`.

| Rows | What |
| --- | --- |
| VE-L001 to VE-L020 | Scripted sweep (`--cards 120 --seed 21`): misses with upper bound, triage agreement, fail-closed export, model use, stage latency, where disagreements go |
| VE-L041 to VE-L060 | Dialogue sweep (voice-intake's dialogue-eval calls replayed end to end, simulated model caller), same rows |
| VE-L100 | Superseded golden build with the simulated model caller: calls whose grounded facts contradict their card |

## What went wrong

The first golden suite was built with the simulated model caller, llama3.2:3b. Read against their cards, 10 of the 20 calls had grounded facts that contradict the card (VE-L100), mostly a life-threatening event, a treatment or a malfunction the card denies ([docs/golden-model-caller-review.md](docs/golden-model-caller-review.md)). A call whose transcript says something else than its card cannot carry the card's category as a regression label, so the suite was rebuilt with the scripted caller; the first build is kept under `cache/superseded/` and feeds nothing.

Reading the rebuilt calls against their cards then found two defects in mdrkit's grounding verifier. On card-5-0019 the extractor grounded "malfunction: false" on the reply "I'm sorry, I really don't know.", and the verifier accepted it: an unknown read as a "no" is exactly the path by which uncertainty could reach not reportable without a person. Spelled identifiers ("M X five five seven nine") were stored as words. mdrkit 0.1.3 rejects yes-or-no facts quoted from replies that do not know and stores spoken identifiers in written form, with known-answer tests (incident INC-002). The golden suite and the sweep were rebuilt on the fix; voice-intake's dialogue eval, some of whose calls replayed differently under it, was re-run with its cached replies (two of its rows moved slightly).

## Skills shown

Voice agents, transcript grounding, human-in-the-loop review, electronic signatures, audit trail, evaluation frameworks, release gating.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
