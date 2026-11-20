# Model cards (summary)

Every model is local and open-weight, pinned by snapshot ID (Ollama manifest digest plus quantization). No model decides reportability, signs, or approves. Aligned with ISO/IEC 42001, self-assessed (control A.4, resources; A.6, life cycle).

| Model | Snapshot ID | Licence (source checked) | Used by | Role | Limits |
| --- | --- | --- | --- | --- | --- |
| nomic-embed-text v1.5 | `ollama/nomic-embed-text:latest@sha256:0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f#F16` | Apache-2.0 (model card, opened 2026-11-20) | ontology-studio | Embeddings for vector, hybrid, graph and hypergraph search and for code suggestion | English text; documents and queries need task prefixes; quality on regulatory text not separately validated |
| Llama 3.2 3B Instruct | `ollama/llama3.2:3b@sha256:a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72#Q4_K_M` | Llama 3.2 Community License (opened 2026-11-21 at https://www.llama.com/llama3_2/license/): use allowed; redistributing the model or derivatives needs the agreement and a "Built with Llama" notice, which does not apply here (local use only) | ontology-studio | Chooses a search strategy for the agentic retriever (one word) | Its choice only routes retrieval; answers are ranked by deterministic code |
