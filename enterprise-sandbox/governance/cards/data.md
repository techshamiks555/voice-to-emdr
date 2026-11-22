# Data cards (index)

Full data cards with source URL, licence, download date, size and SHA-256 live next to the code that downloads each dataset. Aligned with ISO/IEC 42001, self-assessed (control A.7, data for AI systems).

| Dataset | Card | Used by |
| --- | --- | --- |
| openFDA device adverse events, three partitions (CC0; GMDN stripped; narratives scrubbed) | `packages/mdrkit/datacards/device-event-*.md` | ontology-studio (code suggestion, enrichment excerpts), finetune-eval (2025 Q1 coding eval; 2023 partitions for the training scripts and the CAFT check) |
| FDA product classification (foiclass) | `packages/mdrkit/datacards/foiclass.md` | mdrkit device-risk table |
| NCI EVS FDA CDRH terminology subsets, version 26.08e | `packages/mdrkit/datacards/cdrh-ncit-subsets.md`, `ontology-studio/sources.json` | ontology-studio build (labels read at build time, not committed) |
| MT-Bench human judgments (`lmsys/mt_bench_human_judgments`, CC BY 4.0, committed unmodified) | `finetune-eval/artifacts/mtbench/NOTICE.md` (source, licence, pins) | finetune-eval judge validation and preference audit |
| eCFR 21 CFR Part 803 paragraphs (public domain) | `ontology-studio/corpus/ecfr-part803.jsonl` (each row carries its source URL, fetch time and page checksum) | ontology-studio search |
