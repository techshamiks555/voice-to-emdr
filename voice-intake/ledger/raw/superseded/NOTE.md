# Superseded raw files

Outputs of runs made before the extraction schema fix of 2026-11-21. With a nullable boolean
in the JSON schema (`"type": ["boolean", "null"]`), Ollama's constrained decoding made qwen3:4b
return null for every yes/no reply, so no outcome fact was ever grounded and every question was
asked twice. These files are kept as the record of that failure; no ledger row reads them.

- `dialogue-qwen3-4b-llama3.2-3b-nullable-bool.jsonl` and its transcripts: the first call of the
  dialogue eval (seed 11), stopped once the null replies were seen.
- `latency-nullable-bool.jsonl`: the per-stage latency run (4 cards, 2 runs) with the same bug.
