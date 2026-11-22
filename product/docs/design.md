# Voice-to-eMDR: design note

Status: see `project.json`. Last updated 2026-11-22. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

Show, on one reproducible run, that the LLM proposes, deterministic code decides and a person signs: a synthetic complaint call becomes a grounded case, a rule-derived triage with its deadline, a signed record version and an eMDR draft acknowledged by a local mock, with every stage timed and every model call counted.

## Approach

- **Composition through interfaces.** The product imports only the core packages (mdrkit, recordkit, loopkit). Each module is reached through its own interface: `voice call` (voice-intake) for the call and its grounded extraction, `onto suggest` (ontology-studio) for code suggestions, `sandbox serve` (enterprise-sandbox) for the Workbench, its sandbox OIDC provider and the eMDR gateway mock over HTTP. Commands are configurable for a split copy.
- **Stages.** Call (fixed agent texts, model extraction with grounding), code suggestion (ranked IMDRF Annex A codes attached as AI proposals), triage (mdrkit rule engine on trusted facts only; the enterprise context supplies the remedial-action status), Workbench intake through a token-protected API (an unsigned version from the intake system actor), sign-off by a fixture reviewer labelled as scripted after a fresh sign-in, and export. Export of a non-reportable or needs-human case is refused; export of an unsigned version is refused by the database.
- **Golden suite.** Twenty synthetic calls chosen by kind from voice-intake's card pool (benign and malfunction complaints, serious injuries, deaths, 5-day cases, emergencies, user error, ambiguous and unknown-risk reports), run once live with the scripted caller (it answers from its card exactly) and the live extraction model, and cached. Each call is read against its card and given a verdict (`tests/golden_review.json`, sheet in `docs/golden-review.md`). Pytest re-derives triage from each cached case and fails on a missed reportable call, an emergency without the escalation script, agent words outside the fixed texts, or a stale review sheet. It is a regression gate, not a rate; the release gate reads it through the product's eval manifest.
- **Sweeps (rates).** Miss rates come from seeded sweeps, never from the golden suite: 120 cards from mdrkit's generator (seed 21, scripted caller, extraction live, every reply cached), and voice-intake's 30 dialogue-eval calls replayed from its cache with the simulated model caller that run used. Every call goes through every stage, the Workbench included. Shares carry Clopper-Pearson intervals, a zero count its exact upper bound; per-stage latency percentiles carry bootstrap intervals over calls. The call stage's wall time is not reported (a cached reply takes milliseconds); model time is the seconds each reply took when it was made.
- **Diagrams.** `make diagrams` writes the README's three views and the Part 803 decision tree from code.

## Budgets

- Model time: 2 hours on the build laptop CPU. Spent: about 25 minutes on the superseded model-caller golden build, about 4 minutes on the scripted golden build, about 30 minutes on the 120-card sweep, and one recorded live call.
- Scripted run from cache: under ten seconds per call, most of it starting the Workbench and its throwaway database.
- Composition overhead per call (code suggestion, triage, Workbench intake, sign-off and export), excluding model time: a few seconds on CPU.
- Error: zero missed reportable calls in the golden suite (a gate); on the 120-card sweep, misses out of reportable calls with an exact upper bound. With zero misses in about 60 reportable calls the 95% upper bound is near 5%; the sweep cannot show a rate below that.
- Cash: none (local models only).

## Alternatives rejected

- One agent that also decides reportability: the rule engine decides; the model only extracts and suggests.
- Importing module packages directly: it would hide the interfaces the modules publish and break the split repositories.

## Risks

- A simulated model caller is a weak instrument: in the first golden build, 10 of 20 calls had grounded facts that contradict their cards (`docs/golden-model-caller-review.md`), and voice-intake measured the same caller leaving its card in its dialogue eval (VI-L014). The scripted caller removes that error and adds another: its answers are templates, easier to extract than natural speech.

- The voice agent does not ask for the product code (it comes from a system of record in a real deployment), so malfunction cases usually reach the reviewer as needs-human rather than with a category.
- Golden calls are synthetic and seeded; they show regressions, not field accuracy on real calls.
- Not covered here: speech. The composed run is text-in with synthetic word timings; speech-to-text and text-to-speech are measured in voice-intake (WER, critical-token accuracy and per-stage latency).
