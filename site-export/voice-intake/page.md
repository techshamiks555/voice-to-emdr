# Voice Intake

## Status

Demo on bundled data, 2026-11-22. Part of the Voice-to-eMDR demonstration: every call, card and audio file is synthetic; not a medical device; nothing is sent to any regulator.

## Claim

On 30 synthetic calls with a simulated caller, the extractor and grounding verifier captured 0.7415 [0.6376, 0.8311] of the critical facts on the hidden cards (VI-L001), run 2026-11-22 (re-run under mdrkit 0.1.3; first run 2026-11-21) with qwen3:4b as extractor and llama3.2:3b as caller, both pinned by digest, at temperature zero.

## Demo

`demo/demo.cast` (asciinema), recorded from `demo/demo.sh`: the ledger is recomputed from the raw files, then two calls of the dialogue eval are replayed from the committed model cache with their recorded scores checked, an emergency call that ends at the escalation script and a serious-injury call that reaches the rule engine.

## Run it

```bash
uv sync
uv run voice ledger
uv run voice replay-call --card card-12-0000
uv run pytest -q tests/test_dialogue.py tests/test_wer.py tests/test_report.py
```

## How it works

A call loop whose every agent utterance is a fixed text: the opening statement, mdrkit's question templates, read-back of identifiers, the no-advice reply, the escalation script and the closing. A small local model extracts the value and the verbatim quote for the fact just asked; mdrkit's grounding verifier keeps the value only when the quote is in the caller's transcribed speech with matching word timings. The rule engine reads grounded facts only. Piper speaks both sides and faster-whisper transcribes the caller with word timestamps.

## Evals, serving and agents

Evals: critical-fact capture 0.7415 [0.6376, 0.8311] on 30 calls (VI-L001), 0.8425 [0.8, 0.8828] on the 26 non-emergency calls (VI-L011); 0 of 694 agent utterances outside the fixed texts (VI-L005); 0 of 19 reportable cards triaged not reportable (VI-L010); the simulated caller contradicted its card in 20 of 30 calls (VI-L014), which the capture rows count as misses. Speech: corpus WER 0.0775 [0.0597, 0.0959] (VI-L100) and identifiers intact in 0.7193 [0.5917, 0.8192] of replies (VI-L103). Serving: on the build laptop CPU, caller heard to agent audio ready p50 4868.148 ms and p95 6491.9291 ms (VI-L148, VI-L149), above the design note's phone-call target. Agents: the voice agent itself, fixed words, planner-driven questions, extraction as its only model call.

## Built on

faster-whisper and CTranslate2 (MIT) with Systran's small.en conversion; Piper (GPL-3.0) with public-domain-trained voices; qwen3:4b (Apache-2.0) and llama3.2:3b (Llama 3.2 Community License), built with Llama; WER after jiwer, entity accuracy after Earnings-21. Closest tools: Pipecat and LiveKit Agents, voice-agent frameworks that could host this loop but provide no grounding or rule engine.

## Evidence ledger

`ledger/ledger.jsonl`: VI-L001 to VI-L015 (dialogue), VI-L100 to VI-L108 (speech), VI-L140 to VI-L149 (latency).

## What went wrong

A nullable boolean in the extraction schema made qwen3:4b return null for every yes or no under constrained decoding; fixed before any result was reported, runs redone on a new seed. Found after the run: the simulated caller said yes to harm questions its card answered no in 20 of 30 calls (VI-L014), so capture and triage agreement are lower bounds; a faithful caller needs a new run.

## Skills shown

Speech-to-text, text-to-speech, voice agents, transcript grounding, structured output, evaluation frameworks.

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/voice-intake
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/voice-intake/demo/demo.cast
