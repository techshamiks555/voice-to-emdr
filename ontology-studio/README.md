# Ontology Studio (`ontology-studio/`)

**Status: Runnable** (last updated 2026-11-22)

**Claim:** LLM-routed retrieval reached recall@5 of 0.5641 [0.5256, 0.6026] on 624 deterministic questions over the device-problem ontology and 21 CFR 803 (OS-L020), run 2026-11-20 with nomic-embed-text and llama3.2:3b pinned by digest.

Build, edit and search the medical-device problem ontology as a product with a lifecycle: a deterministic SKOS/OWL build from pinned sources with PROV-O provenance and a reproducible release hash; changes only through change requests that pass SHACL, reasoner, ID and reference gates, show their impact, and carry a human e-signature (two for breaking changes); versioned releases with diffs, notes and rollback; and six search strategies compared on one question set. This is part of a demonstration: it is not a medical device and nothing is sent to any regulator.

## Run it

From this folder, on a machine with `uv` (Python 3.12 is fetched by uv if missing). Network is needed once, to download the pinned terminology file (under one megabyte); every model call replays from the committed cache.

<!-- quickstart:start -->
```bash
uv sync
uv run onto fetch
uv run onto build
uv run onto check
uv run onto lookup A140801
LOOPKIT_OFFLINE=1 uv run onto bench --runs 1 --out .runtime/search-replay.jsonl
uv run onto ledger
```
<!-- quickstart:end -->

`onto check` rebuilds release 0.1.0 from the pinned sources and compares its hash with `releases/index.json`. The benchmark replay re-runs all six strategies on all questions from cached embeddings and cached strategy choices, and reports whether every retrieved list matches the committed run. `onto ledger` recomputes `ledger/ledger.jsonl` from the raw results.

Other commands: `onto validate <request.json>` (gates, impact analysis, diff and next version), `onto demo-review <request.json>` (a scripted signed review in a throwaway PostgreSQL container, with a fixture reviewer labelled as scripted), `onto search`, `onto sparql`, `onto diff`, `onto rollback`, `onto-mcp` (MCP server over stdio) and `uvicorn --factory ontology_studio.api:app_from_env` (local HTTP API and review page; bind to localhost only).

## How it works

- **Build.** The pinned NCI EVS FDA CDRH terminology subset file (archived version 26.08e) gives FDA codes, NCIt C-codes and IMDRF codes. IMDRF codes become SKOS concepts in one scheme per annex, with the hierarchy from the nearest existing code prefix and `skos:exactMatch` mappings to NCIt and FDA codes. The project's own 21 CFR 803 concepts (`src/ontology_studio/own/mdr803.ttl`, my own wording, OWL 2 RL) and the mdrkit triage rule table join them. Each source sits in its own named graph with PROV-O provenance (source, checksum, import run). The release hash is SHA-256 over sorted N-Quads; the run identity is a hash of inputs and code, never a clock time.
- **Edit.** Change requests (add concept, set label or definition, deprecate, move, add mapping, add shape) compile to SPARQL 1.1 Update. Concepts are never deleted. Gates: SHACL shapes over the ontology (pySHACL), OWL 2 RL consistency (owlrl), immutable IDs, and references from rules and consumer contracts. A synonym can carry an OBO-style scope (exact, narrow, broad or related, the oboInOwl properties); shapes after the OBO Academy synonym validation rules reject a synonym that repeats the concept's label or carries two scopes on one concept, and warn, without failing, when two concepts share an exact synonym. Impact analysis lists touched shapes, rules, contracts, index entries and stored records. Review goes through recordkit: a human re-authenticates and signs; a breaking change needs two approvers; applying records an export the database refuses without those signatures. The AI can propose, never sign or apply.
- **Search.** Documents are concepts (labels), Part 803 paragraphs (`corpus/ecfr-part803.jsonl`, public domain) and n-ary facts. Strategies: BM25, vector (nomic-embed-text), hybrid (reciprocal rank fusion), a GraphRAG-style graph expansion, a HyperGraphRAG-style hyperedge retrieval, and an LLM that picks one of them per question. The two graph strategies are simplified re-implementations over this ontology, not either paper's code. Every result carries the ontology version.
- **Interfaces.** The `onto` CLI, an MCP server with read tools, a code guardrail (`check_codes`) and `propose_change` only, a local HTTP API, and a server-rendered review page.

Term labels and definitions are read from the local download at build time and are not committed: committed files carry codes only (see Built on).

## Evals, serving and agents

**Evals.**

- Change gates: all 27 seeded invalid change requests (cycles, dangling mappings, duplicate preferred labels, deleting or orphaning a used concept, empty definitions, missing replacements, a synonym repeating the concept's label, conflicting synonym scopes) were rejected, a share of 1.0 [0.8723, 1.0] (OS-L001); seeded valid requests, scoped synonyms included, were falsely rejected at a share of 0.0 with an upper bound of 0.2209 (OS-L002).
- Impact analysis: every consumer contract that failed on a seeded change was predicted, recall 1.0 [0.782, 1.0] (OS-L003), with precision 1.0 [0.782, 1.0] (OS-L004) after the fix described below.
- Reproducibility: 3 of 3 independent rebuilds reproduced the release hash, share 1.0 [0.2924, 1.0] (OS-L005).
- Search, recall@5 on 624 questions (OS-L010 to OS-L021): BM25 0.5128 (OS-L010), vector 0.3622 (OS-L012), hybrid 0.4567 (OS-L014), graph 0.4712 (OS-L016), hypergraph 0.4792 (OS-L018), LLM-routed 0.5641 (OS-L020). Paired differences: LLM-routed minus BM25 0.0513 [0.024, 0.0785] (OS-L051); graph minus hybrid 0.0144 [0.0048, 0.0256] (OS-L048); hypergraph minus hybrid 0.0224 [0.0112, 0.0353] (OS-L049); hybrid minus BM25 -0.0561 [-0.0897, -0.0224] (OS-L046). By question type (OS-L022 to OS-L045): BM25 wins code crosswalks, recall 1.0 (OS-L022), vector wins definition-to-concept questions, 0.485 [0.42, 0.555] (OS-L029), and no strategy does well on parent-category questions, all between 0.21 (OS-L034) and 0.26 (OS-L038). Regulation questions are few, 24, so their intervals are wide (OS-L040 to OS-L045).
- Code suggestion (retrieval baseline for finetune-eval): on 300 openFDA 2025 Q1 reports with silver codes, the top-5 hit rate was 0.1667 [0.1233, 0.21] for hybrid retrieval (OS-L085), and the hybrid minus BM25 top-5 difference was 0.02 [-0.0067, 0.05], an interval that contains zero (OS-L087). Label retrieval alone is a weak coder.

**Serving.** Retrieval latency with the query vector cached, one request at a time on the build laptop CPU: BM25 p50 6.8945 ms (OS-L052) and p95 25.7373 ms (OS-L053); hybrid p95 50.3901 ms (OS-L057); hypergraph p95 55.406 ms (OS-L061). The LLM-routed strategy adds a live model call: p50 971.5785 ms (OS-L062) and p95 1841.5724 ms (OS-L063) with the chooser on CPU. Every latency above is reported beside its strategy's recall in the same ledger. The GPU was not used: CUDA initialisation failed on the build machine.

**Agents.** The MCP server serves the agent harness; `check_codes` is the guardrail that rejects out-of-ontology codes in agent output; the LLM-routed retriever is a small agentic step; the enrichment agent files synonym change requests that stop at "awaiting review". Enrichment eval (run 2026-11-22, qwen3:8b on CPU, pinned by digest): with the synonyms of a seeded 10% of the concepts that have synonyms and definitions held out (70 concepts, 70 synonyms), the agent recovered 7, recall 0.1 [0.0412, 0.1952] (OS-L090); 7 of its 207 proposals matched a held-out synonym exactly after normalisation, precision 0.0338 [0.0137, 0.0684] (OS-L091). Exact matching counts a valid synonym that was not held out as a miss, so precision is a lower bound on usefulness that only a reviewer can settle; the 70 change requests wait for one.

## Built on

- Standards: W3C SKOS, OWL 2 (RL profile), SHACL and SHACL Advanced Features, SPARQL 1.1 Update, PROV-O, RDF 1.1 datasets, JSON-LD 1.1; the Model Context Protocol (version 2026-07-28).
- Data: NCI EVS FDA CDRH terminology subsets (NCIt content CC BY 4.0; the subset file states no licence of its own, so its terms are not verified and its labels are not redistributed), FDA MDR adverse event codes, IMDRF N43 annex structure (codes used as identifiers; the IMDRF website terms limit reuse of its files to non-commercial personal, research or internal use), eCFR 21 CFR Part 803 (public domain), openFDA device events (CC0, GMDN stripped).
- Libraries: rdflib, pySHACL, owlrl, pyoxigraph, rank-bm25, the MCP Python SDK 2.3.0, FastAPI. Models: nomic-embed-text v1.5 (Apache-2.0), Llama 3.2 3B (Llama 3.2 Community License) and, for the enrichment agent, Qwen3 8B (Apache-2.0), all local through Ollama; built with Llama. Licences are listed in [CITATIONS.md](CITATIONS.md).
- Prior art: HyperGraphRAG (Luo et al., arXiv 2503.21322), GraphRAG (Edge et al., arXiv 2404.16130), LightRAG (arXiv 2410.05779); the OBO Academy obook (CC0-1.0), whose synonym validation rules the synonym gates follow.
- Closest existing tools and the overlap: Protege and WebProtege, and VocBench, edit OWL and SKOS ontologies with richer editing than this; ROBOT and the Ontology Development Kit build, check, diff and release ontologies, overlapping the build and release steps; Microsoft GraphRAG and LightRAG search graphs built from text. This module joins editing, release and search for one regulated terminology, and adds AI change proposals that stop at a human signature, impact analysis against downstream rules and contracts, and interval-backed comparisons of search strategies. GitHub has other projects named "ontology-studio" (for example uengine-oss/ontology-studio, agentic ontology building and search); this one is unrelated.

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl), each with its raw file under `ledger/raw/`, run date, pinned model snapshot, seed, config hash, hardware and git commit. Raw files hold codes and outcomes only.

| Rows | What |
| --- | --- |
| OS-L001, OS-L002 | Change-gate eval |
| OS-L003 to OS-L007 | Impact analysis (after and before the fix), reproducibility |
| OS-L010 to OS-L051 | Search quality by strategy and question type, paired differences |
| OS-L052 to OS-L063 | Retrieval latency by strategy |
| OS-L080 to OS-L087 | Code suggestion on openFDA silver labels |
| OS-L090, OS-L091 | Enrichment agent: held-out synonym recall and proposal precision |

## What went wrong

The first impact analysis flagged every consumer contract whose code a change touched, including label-only edits and the replacement concept of a deprecation. On the seeded changes it caught every real contract failure but its precision was 0.6522 [0.4273, 0.8362] (OS-L007). Contracts check only existence, deprecation and parent, so only deprecate, delete and move can break them; after restricting the prediction to those operations, precision rose to 1.0 [0.782, 1.0] (OS-L004) with recall unchanged (OS-L003). The first run's raw results are kept as `ledger/raw/impact-0.1.0-v1.jsonl`. The fix was made after seeing the first run, on the same seeded cases, so the later precision is not an independent estimate.

## Skills shown

Ontology engineering, ontology versioning, provenance, SHACL, SPARQL, GraphRAG, HyperGraphRAG, MCP servers, human-in-the-loop review, electronic signatures, evaluation frameworks.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
