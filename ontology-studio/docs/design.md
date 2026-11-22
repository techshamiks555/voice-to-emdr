# Ontology Studio: design note

Last updated 2026-11-22.

## Problem

The rule engine, the coding model, the agent and the search indexes all depend on one terminology: medical-device problem codes and the 21 CFR 803 concepts behind reportability. If that terminology changes without review, a code can disappear under a golden test, a rule can lose the concept it implements, or an agent can emit a code that no longer exists. The terminology needs a lifecycle: built reproducibly from pinned sources, changed only through reviewed and reversible steps, released with versions every consumer can pin, and searchable by people and agents.

## Approach

**Build.** A deterministic build reads three pinned inputs: the FDA CDRH terminology subset file published by NCI EVS (archived version 26.08e: FDA codes, NCIt C-codes, IMDRF codes, FDA preferred terms and definitions), the project's own 21 CFR 803 concepts (`own/mdr803.ttl`, written in my own words, OWL 2 RL), and the mdrkit triage rule table. Terminology becomes SKOS concept schemes, one per IMDRF annex; the hierarchy comes from the nearest existing code prefix; NCIt and FDA codes are `skos:exactMatch` mappings. Every triple sits in a named graph for its source, and a provenance graph records for each named graph its source, checksum and import run (PROV-O). The run identifier is a hash of inputs and build code, never a clock time, so the release hash (SHA-256 over sorted N-Quads, no blank nodes) is reproducible.

**Edit.** A change request is a structured patch (add concept, set label, set definition, deprecate, move, add mapping, add shape) with an author (human or AI), rationale and evidence, compiled to SPARQL 1.1 Update. Deletion is never applied: released concepts are deprecated with a replacement. Gates on every request: SHACL shapes over the ontology itself (pySHACL, advanced mode for SPARQL targets), an OWL 2 RL closure for consistency (owlrl), an immutable-ID check against the base release, and a reference check against rules and consumer contracts. A synonym may carry an OBO-style scope (exact, narrow, broad or related, the oboInOwl properties) asserted beside skos:altLabel. Three shapes follow the OBO Academy synonym validation rules: a synonym that repeats the concept's own preferred label is rejected, one literal with two scopes on one concept is rejected, and a synonym that counts as exact on two concepts (no scope means exact) is surfaced as a warning for the reviewer, not a failure, because an acronym can legitimately be shared. These shapes sit in their own file outside the build's code digest, so release 0.1.0 keeps its published hash; the release data was checked clean against them (zero violations across 709 synonyms) before they were added. Impact analysis reports touched shapes, rules, consumer contracts, search-index entries and stored records. Review goes through recordkit: the request is a record, approval is a human e-signature after re-authentication, a breaking change needs two approvers, and applying a request records an export that the database refuses without those signatures. Releases follow semantic versions (major for deprecation, move or changed definition; minor for additions; patch for a preferred-label change), carry notes generated from the diff, and can be rolled back.

**Search.** Concepts, Part 803 paragraphs and n-ary facts are indexed per release. Strategies: BM25 (vectorless), vector (nomic-embed-text through the loopkit client, cached), hybrid (reciprocal rank fusion), a GraphRAG-style graph expansion, a HyperGraphRAG-style hyperedge retrieval, and an LLM strategy chooser. Every result carries the ontology version.

**Interfaces.** The `onto` CLI, an MCP server (read tools, a code guardrail and `propose_change` only), a local HTTP API, and a server-rendered review page.

## Budgets

- Release build: under 10 seconds on the build laptop CPU; gates on a change request: under 5 seconds.
- Search benchmark: regenerates from cached model outputs in under five minutes.
- Lookup latency: well under the 2-second voice turn budget; retrieval latency is reported per strategy with its quality, never alone.
- Model time: 5 hours budgeted; the benchmark needs only an embedding model and a 3B strategy chooser.

## Alternatives rejected

- A hosted triple store (Fuseki, GraphDB): operational weight with no gain at a few thousand concepts; pyoxigraph runs SPARQL in process.
- Editing the ontology file in place: no review, no impact analysis, no rollback, no provenance for the edit.
- Committing IMDRF or FDA term labels: the IMDRF website terms limit reuse to non-commercial personal, research or internal use, and FDA terms are harmonised with IMDRF wording, so labels are read from the local download at build time and only codes are committed.
- Running the reasoner over the whole SKOS terminology: SKOS integrity is better checked by SHACL; OWL 2 RL is applied to the OWL-modelled 803 concepts.
- Official GraphRAG or HyperGraphRAG code: both build an LLM-extracted graph from free text; here the graph already exists, so simplified variants over the ontology are compared instead.

## Risks

- The NCI EVS subset file states no licence of its own; NCIt is CC BY 4.0. If its terms turn out to be stricter, the build still works from the FDA code file, but this is not verified.
- Small question sets for regulation questions give wide intervals; the README leads with intervals.
- Silver labels for code suggestion come from reporters and FDA staff and are noisy.
- The reasoner covers a small OWL fragment; it would not catch modelling errors expressed only in SKOS.
- The review page is local only; signing goes through the CLI's passphrase re-authentication until the Workbench (enterprise-sandbox) provides OIDC sign-in.

## Part 803 and records context

Records and signatures are Part 11-style: modeled on 21 CFR 11.10(e), 11.50 and 11.70, not validated and not a compliance claim.
