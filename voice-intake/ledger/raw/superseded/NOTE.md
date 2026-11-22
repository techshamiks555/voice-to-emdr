# Superseded raw files

Outputs of runs made before the extraction schema fix of 2026-11-21. With a nullable boolean
in the JSON schema (`"type": ["boolean", "null"]`), Ollama's constrained decoding made qwen3:4b
return null for every yes/no reply, so no outcome fact was ever grounded and every question was
asked twice. These files are kept as the record of that failure; no ledger row reads them.

- `dialogue-qwen3-4b-llama3.2-3b-nullable-bool.jsonl` and its transcripts: the first call of the
  dialogue eval (seed 11), stopped once the null replies were seen.
- `latency-nullable-bool.jsonl`: the per-stage latency run (4 cards, 2 runs) with the same bug.

Outputs of the seed-12 dialogue eval as first run on 2026-11-21 with mdrkit 0.1.2, whose
grounding verifier accepted a yes-or-no fact quoted from a reply that does not know the answer
("I'm sorry, I really don't know." grounded as false). mdrkit 0.1.3 rejects such facts; under it,
8 of these 30 calls no longer replay to the recorded score (4 ground fewer facts, 4 ask a question
again and so differ from that turn on). The eval was re-run under 0.1.3 on 2026-11-22 with every
cached reply reused; these files feed no ledger row.

- `dialogue-qwen3-4b-llama3.2-3b-verifier-0.1.2.jsonl` and its transcripts.
