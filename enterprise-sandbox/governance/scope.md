# Scope of the AI management system

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed.

## In scope

- The Voice-to-eMDR demonstration in this repository: the three core packages (`loopkit`, `mdrkit`, `recordkit`), the six modules and the product folder.
- The AI components: speech-to-text, the extraction and coding models, the LLM judge, the agent harness and its gateway, the ontology enrichment agent.
- The data the system uses: openFDA and MAUDE public records (with GMDN content removed), FDA classification and code files, the NCI EVS CDRH subset file read at build time, and synthetic calls and scenarios.
- The people involved: the owner, acting as AI system owner, reviewer and approver; scripted fixture accounts used only in tests and recorded demos, labelled as scripted.

## Out of scope

- Real adverse-event reporting, real patients and real complaints. The system is a demonstration.
- Any connection to the FDA or another regulator. The eMDR gateway is a local mock.
- Public deployment. Nothing runs on a public endpoint and no phone number is published.
- Any employer or client system or data.

## Interfaces

The modules talk to each other only through versioned interfaces: MCP servers, HTTP APIs, eval manifests and pinned artifacts.
