# Voice latency on a laptop CPU

Measured 2026-11-21 on the build laptop CPU with no GPU (CUDA initialisation failed on that machine, so every model ran on CPU through Ollama), two runs of four synthetic calls through the full audio path: Piper speech for the caller, faster-whisper small.en transcription with word timings, qwen3:4b extraction, mdrkit's planner, Piper speech for the agent's next line. Rows VI-L140 to VI-L149 in `ledger/ledger.jsonl`, raw file `ledger/raw/latency.jsonl` with the exact hardware string; intervals are bootstrap intervals over the two runs. Every call is synthetic.

## Where a turn goes

From the moment the caller's reply has been heard to the moment the agent's reply audio is ready:

| Stage | p50 | p95 |
| --- | --- | --- |
| Speech-to-text of the caller's reply | 1639.7 ms (VI-L140) | 2447.04 ms (VI-L141) |
| Grounded extraction (one model call) | 3089.4 ms (VI-L142) | 4581.6 ms (VI-L143) |
| Planner step | 0.156 ms (VI-L144) | 0.2315 ms (VI-L145) |
| Text-to-speech of the agent's next line | 116.15 ms (VI-L146) | 176.68 ms (VI-L147) |
| Whole turn | 4868.148 ms (VI-L148) | 6491.9291 ms (VI-L149) |

The design note set a 5-second p95 turn as the bar for a phone call. The measured p95 is above it (VI-L149) and the p50 is just under it (VI-L148). The extraction call is the largest stage, then transcription; the planner and speech synthesis are small. Turns answered from the run's model cache (a question asked again with an identical transcription) are left out of the extraction and whole-turn rows, so the figures above are for turns that called the model.

## What the numbers do not cover

- No GPU figure exists. Extraction on a GPU, which would most likely shorten the largest stage, is not measured in this build.
- The latency run used small.en; base.en is pinned but its latency in the call loop is not measured.
- Transcription runs on whole replies after the caller stops; streaming transcription is not built.
- Network and telephony delay are absent: audio stays on the machine.
- Four calls per run is a small sample; the intervals show the run-to-run spread on this machine, not across machines.

## Options, none measured here

- Serve the extractor on a GPU, or a smaller extractor once its capture rate is measured against qwen3:4b on the same cards.
- Start extraction on a partial transcript and confirm it when the reply ends.
- Skip the model call for read-back confirmations, which the planner already knows how to parse.
- Keep the fixed-words rule: any spoken filler that masks latency has to be one of the fixed texts, written and reviewed like the others.

Speech accuracy in the same setting: corpus WER 0.0775 [0.0597, 0.0959] (VI-L100), and identifiers intact in 0.7193 [0.5917, 0.8192] of replies that carried one (VI-L103), which is why identifiers are read back.
