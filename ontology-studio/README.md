# Ontology Studio (`ontology-studio/`)

**Status: Design (not built)** (last updated 2026-11-20)

**Claim:** No measured result yet. This module will measure the release-hash reproducibility check, seeded invalid change requests rejected out of planted, and recall@5 for each search strategy on a seeded question set.

Build, edit and search the medical-device problem ontology: SKOS and OWL from pinned sources, change requests behind SHACL and reasoner gates with human sign-off, versioned releases, and search strategies compared on one question set.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Build checks, change-gate rejection of seeded invalid requests, impact analysis, enrichment recall, search recall@k and code-suggestion accuracy. Not run yet.
- **Serving:** Lookup, SPARQL and retrieval latency at fixed concurrency; index build cost. Not run yet.
- **Agents:** MCP server with read tools and `propose_change`; enrichment agent; SHACL guardrail. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: IMDRF label reuse terms are not confirmed, so labels are fetched at build time rather than redistributed; small question sets give wide intervals.

## Skills shown

Planned: Ontology engineering, SHACL, SPARQL, ontology versioning, provenance, GraphRAG, HyperGraphRAG, MCP servers, human-in-the-loop review.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
