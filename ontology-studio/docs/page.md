# Ontology Studio

## Status

Runnable, 2026-11-22. Part of the Voice-to-eMDR demonstration: not a medical device; nothing is sent to any regulator.

## Claim

LLM-routed retrieval reached recall@5 of 0.5641 [0.5256, 0.6026] on 624 deterministic questions over the device-problem ontology and 21 CFR 803 (OS-L020), run 2026-11-20 with nomic-embed-text and llama3.2:3b pinned by digest.

## Demo

`demo/demo.cast` (asciinema, about forty seconds), recorded from `demo/demo.sh`: build and reproduce the release hash, reject a change that would create a cycle, refuse to apply an AI-proposed synonym until a scripted fixture reviewer signs, suggest codes for a narrative, and regenerate the ledger.

## Run it

```bash
uv sync
uv run onto fetch
uv run onto build
uv run onto check
uv run onto lookup A140801
LOOPKIT_OFFLINE=1 uv run onto bench --runs 1 --out .runtime/search-replay.jsonl
uv run onto ledger
```

## How it works

A deterministic SKOS/OWL build from the pinned FDA CDRH terminology subsets, the project's own 21 CFR 803 concepts and the triage rule table, with PROV-O provenance per named graph and a reproducible release hash. Change requests compile to SPARQL Update and pass SHACL, OWL 2 RL, immutable-ID and reference gates; impact analysis covers rules and downstream contracts; a human signs through recordkit, two humans for breaking changes. Six search strategies run over concepts, Part 803 paragraphs and n-ary facts.

## Evals, serving and agents

Evals: all 27 seeded invalid change requests rejected (OS-L001); impact analysis recall 1.0 [0.782, 1.0] (OS-L003); release hash reproduced on every rebuild (OS-L005); recall@5 by strategy, with LLM-routed retrieval ahead of BM25 by 0.0513 [0.024, 0.0785] (OS-L051). Serving: retrieval latency per strategy beside its quality, BM25 p95 25.7373 ms (OS-L053), on CPU. Agents: an MCP server with a code guardrail and propose-only edits; an LLM strategy chooser; an enrichment agent whose proposals stop at review; it recovered 7 of 70 held-out synonyms, recall 0.1 [0.0412, 0.1952] (OS-L090).

## Built on

W3C SKOS, OWL 2 RL, SHACL, SPARQL 1.1 Update, PROV-O; rdflib, pySHACL, owlrl, pyoxigraph; HyperGraphRAG and GraphRAG as prior art (simplified re-implementations here). Closest tools: Protege, VocBench, ROBOT and the Ontology Development Kit (editing and release), Microsoft GraphRAG and LightRAG (graph search). The overlap and the difference are stated in the README. Models: nomic-embed-text (Apache-2.0) and llama3.2:3b (Llama 3.2 Community License), local through Ollama; built with Llama.

## Evidence ledger

`ledger/ledger.jsonl`, rows OS-L001 to OS-L091, each with its raw file, run date, pinned snapshot and interval.

## What went wrong

The first impact analysis flagged label-only edits as contract-breaking, so its precision was 0.6522 [0.4273, 0.8362] (OS-L007); restricting predictions to deprecate, delete and move raised it to 1.0 [0.782, 1.0] (OS-L004) on the same seeded cases.

## Skills shown

Ontology engineering, ontology versioning, provenance, SHACL, SPARQL, GraphRAG, HyperGraphRAG, MCP servers, human-in-the-loop review, electronic signatures.

## Links

- Module repository (after the owner splits it): https://github.com/techshamiks555/ontology-studio
- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/ontology-studio
