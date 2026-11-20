# Data cards (index)

Full data cards with source URL, licence, download date, size and SHA-256 live next to the code that downloads each dataset. Aligned with ISO/IEC 42001, self-assessed (control A.7, data for AI systems).

| Dataset | Card | Used by |
| --- | --- | --- |
| openFDA device adverse events, three partitions (CC0; GMDN stripped; narratives scrubbed) | `packages/mdrkit/datacards/device-event-*.md` | ontology-studio (code suggestion), later finetune-eval |
| FDA product classification (foiclass) | `packages/mdrkit/datacards/foiclass.md` | mdrkit device-risk table |
| NCI EVS FDA CDRH terminology subsets, version 26.08e | `packages/mdrkit/datacards/cdrh-ncit-subsets.md`, `ontology-studio/sources.json` | ontology-studio build (labels read at build time, not committed) |
| eCFR 21 CFR Part 803 paragraphs (public domain) | `ontology-studio/corpus/ecfr-part803.jsonl` (each row carries its source URL, fetch time and page checksum) | ontology-studio search |
