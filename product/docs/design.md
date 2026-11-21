# Voice-to-eMDR: design note

Status: Design (not built). Last updated 2026-11-21. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

Show, on one reproducible run, that the LLM proposes, deterministic code decides and a person signs: a synthetic complaint call becomes a grounded case, a rule-derived triage with its deadline, a signed record version and an eMDR draft acknowledged by a local mock, with every stage timed and every model call counted.

## Approach

- **Composition through interfaces.** The product imports only the core packages (mdrkit, recordkit, loopkit). Each module is reached through its own interface: `voice call` (voice-intake) for the call and its grounded extraction, `onto suggest` (ontology-studio) for code suggestions, `sandbox serve` (enterprise-sandbox) for the Workbench, its sandbox OIDC provider and the eMDR gateway mock over HTTP. Commands are configurable for a split copy.
- **Stages.** Call (fixed agent texts, model extraction with grounding), code suggestion (ranked IMDRF Annex A codes attached as AI proposals), triage (mdrkit rule engine on trusted facts only; the enterprise context supplies the remedial-action status), Workbench intake through a token-protected API (an unsigned version from the intake system actor), sign-off by a fixture reviewer labelled as scripted after a fresh sign-in, and export. Export of a non-reportable or needs-human case is refused; export of an unsigned version is refused by the database.
- **Golden suite.** Twenty synthetic calls chosen by kind from voice-intake's card pool (benign and malfunction complaints, serious injuries, deaths, 5-day cases, emergencies, user error, ambiguous and unknown-risk reports), run once live with a model caller and cached. Pytest re-derives triage from each cached case and fails on a missed reportable call, an emergency without the escalation script, or agent words outside the fixed texts. It is a regression gate, not a rate; the release gate reads it through the product's eval manifest.
- **Diagrams.** `make diagrams` writes the README's three views and the Part 803 decision tree from code.

## Budgets

- Model time: 2 hours on the build laptop CPU (golden calls and one live run).
- Scripted run from cache: well under two minutes, most of it starting the Workbench and its throwaway database.
- Error: zero missed reportable calls in the golden suite.

## Alternatives rejected

- One agent that also decides reportability: the rule engine decides; the model only extracts and suggests.
- Importing module packages directly: it would hide the interfaces the modules publish and break the split repositories.

## Risks

- The voice agent does not ask for the product code (it comes from a system of record in a real deployment), so malfunction cases usually reach the reviewer as needs-human rather than with a category.
- Golden calls are synthetic and seeded; they show regressions, not field accuracy on real calls.
