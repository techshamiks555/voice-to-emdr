# Citations: ontology-studio

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules.

## Standards and specifications

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| SKOS Simple Knowledge Organization System Reference (W3C) | https://www.w3.org/TR/skos-reference/ | 2026-11-21 | Concept schemes, broader, mappings; at most one skos:prefLabel per language tag (SHACL shape) |
| Shapes Constraint Language (SHACL) (W3C) | https://www.w3.org/TR/shacl/ | 2026-11-21 | Shapes over the ontology; sh:uniqueLang; SPARQL-based constraints |
| SHACL Advanced Features (W3C Note) | https://www.w3.org/TR/shacl-af/ | 2026-11-21 | SPARQL-based targets used for whole-graph checks |
| OWL 2 Web Ontology Language Profiles (Second Edition) (W3C) | https://www.w3.org/TR/owl2-profiles/ | 2026-11-21 | OWL 2 RL chosen for rule-based reasoning; OWL 2 EL as the alternative |
| OWL 2 Structural Specification (W3C) | https://www.w3.org/TR/owl2-syntax/ | 2026-11-21 | owl:deprecated annotation for deprecated concepts |
| SPARQL 1.1 Update (W3C) | https://www.w3.org/TR/sparql11-update/ | 2026-11-21 | Change requests compiled to INSERT DATA and DELETE WHERE operations |
| PROV-O: The PROV Ontology (W3C) | https://www.w3.org/TR/prov-o/ | 2026-11-21 | prov:wasDerivedFrom, prov:wasGeneratedBy, prov:used on every named graph |
| RDF 1.1 Concepts and Abstract Syntax (W3C) | https://www.w3.org/TR/rdf11-concepts/ | 2026-11-21 | RDF datasets and named graphs for per-source provenance |
| RDF Schema 1.1 (W3C) | https://www.w3.org/TR/rdf-schema/ | 2026-11-21 | rdfs:subClassOf in the 21 CFR 803 classes |
| JSON-LD 1.1 (W3C) | https://www.w3.org/TR/json-ld11/ | 2026-11-21 | JSON-LD release artifact |
| Model Context Protocol specification, version 2026-07-28 | https://modelcontextprotocol.io/specification | 2026-11-20 | MCP tools exposed by the server; human in the loop for tool use |

## Data

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| NCI EVS FDA CDRH terminology subsets, archived version 26.08e | https://evs.nci.nih.gov/ftp1/FDA/CDRH/Archive/CDRH_2026/FDA-CDRH_NCIt_Terminology_Subsets_2026-08-31.txt | 2026-11-20 | Pinned build input: FDA codes, NCIt C-codes, IMDRF codes, FDA preferred terms and definitions (checksum in `sources.json`) |
| NCI EVS CDRH About page | https://evs.nci.nih.gov/ftp1/FDA/CDRH/About.html | 2026-11-20 | Column meanings of the subset file |
| NCI Thesaurus terms of use | https://evs.nci.nih.gov/ftp1/NCI_Thesaurus/ThesaurusTermsofUse.htm | 2026-11-20 | NCIt content is CC BY 4.0; the subset file's own terms are not verified |
| FDA, MDR Adverse Event Codes | https://www.fda.gov/medical-devices/mandatory-reporting-requirements-manufacturers-importers-and-device-user-facilities/mdr-adverse-event-codes | 2026-11-20 | FDA codes harmonised with IMDRF annexes A-G, one IMDRF code per FDA code |
| IMDRF Adverse Event Terminology (N43), Release No. 2026 | https://www.imdrf.org/documents/terminologies-categorized-adverse-event-reporting-aer-terms-terminology-and-codes | 2026-11-20 | Annex structure; IMDRF codes used as identifiers |
| IMDRF website terms and conditions | https://www.imdrf.org/terms-and-conditions | 2026-11-20 | Reuse limited to non-commercial personal, research or internal use: why labels are not committed |
| eCFR 21 CFR Part 803 section pages | https://www.ecfr.gov/current/title-21/chapter-I/subchapter-H/part-803 | 2026-11-20 | Regulation corpus (`corpus/ecfr-part803.jsonl`, public domain) and the citations on the project's own concepts |
| openFDA device adverse event data (2025 Q1 partition, via `make data`) | https://open.fda.gov/apis/device/event/ | 2026-11-20 | Narratives and silver codes for the code-suggestion evaluation (CC0; GMDN stripped, narratives scrubbed) |

## Prior art and closest tools

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Luo et al., "HyperGraphRAG" (arXiv 2503.21322, NeurIPS 2025) | https://arxiv.org/abs/2503.21322 | 2026-11-20 | n-ary facts as hyperedges; entity and hyperedge retrieval with bidirectional expansion (simplified here) |
| HyperGraphRAG official code (MIT) | https://github.com/LHRLAB/HyperGraphRAG | 2026-11-20 | Licence check; not used |
| Edge et al., "From Local to Global: A Graph RAG Approach to Query-Focused Summarization" (arXiv 2404.16130) | https://arxiv.org/abs/2404.16130 | 2026-11-20 | GraphRAG: LLM-built entity graph and community summaries (this module uses a simplified graph expansion instead) |
| microsoft/graphrag (MIT) | https://github.com/microsoft/graphrag | 2026-11-20 | Closest RAG tool; not used |
| Guo et al., "LightRAG" (arXiv 2410.05779) and HKUDS/LightRAG (MIT) | https://arxiv.org/abs/2410.05779 | 2026-11-20 | Graph plus vector retrieval; closest RAG tool; not used |
| Protege | https://protege.stanford.edu/ | 2026-11-20 | Closest editor (desktop and WebProtege); BSD-style licence |
| VocBench | https://vocbench.uniroma2.it/ | 2026-11-20 | Closest collaborative SKOS/OWL editor |
| ROBOT | https://robot.obolibrary.org/ | 2026-11-20 | Closest release tool: reason, report, diff, verify (BSD-3-Clause) |
| Ontology Development Kit | https://github.com/INCATools/ontology-development-kit | 2026-11-20 | Closest release workflow toolbox (BSD-3-Clause) |
| OBO Academy obook (OBO Semantic Engineering Training, CC0-1.0): synonym validation, synonym properties and synonym types references | https://oboacademy.github.io/obook/ ; https://oboacademy.github.io/obook/reference/synonym-validation/ ; https://oboacademy.github.io/obook/reference/synonyms-properties/ ; https://oboacademy.github.io/obook/reference/synonyms-types/ ; https://api.github.com/repos/OBOAcademy/obook | 2026-11-22 | The synonym gates: a synonym must not repeat the concept's label, one synonym cannot carry two scopes, a synonym exact on two concepts is flagged (a warning there and here, since acronyms can be shared); the four oboInOwl synonym scopes |
| nomic-embed-text v1.5 model card (Apache-2.0) | https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 | 2026-11-20 | Embedding model; task prefixes search_document and search_query; 768 dimensions |
| Ollama library: nomic-embed-text | https://ollama.com/library/nomic-embed-text | 2026-11-20 | Local serving of the embedding model |
| uengine-oss/ontology-studio on GitHub (name check); PyPI has no project named ontology-studio (HTTP 404) | https://api.github.com/repos/uengine-oss/ontology-studio ; https://pypi.org/pypi/ontology-studio/json | 2026-11-22 | Another, unrelated project uses the name "ontology-studio" (described as agentic ontology building and search) |

## Libraries (licences checked on PyPI and by installing, 2026-11-20)

rdflib 7.6.0 (BSD-3-Clause), pySHACL 0.40.2 (Apache-2.0), owlrl 7.6.2 (W3C software licence), pyoxigraph 0.5.13 (MIT or Apache-2.0), rank-bm25 0.2.2 (Apache-2.0, no release since 2022), mcp 2.3.0 (MIT; 2.x renamed FastMCP to MCPServer, see https://py.sdk.modelcontextprotocol.io/v2/migration/), FastAPI (MIT), uvicorn (BSD-3-Clause), httpx (BSD-3-Clause).
