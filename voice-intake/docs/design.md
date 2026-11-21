# Voice Intake: design note

Status: Design (not built). Last updated 2026-11-21. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

A complaint arrives as a phone call. The intake has to open with a fixed statement (a demonstration, nothing goes to the FDA, call emergency services in an emergency), ask what the reportability rules need, get identifiers exactly right, never give medical advice, stop at once when someone is in danger, and leave a transcript in which every recorded fact points to the caller's own words with timings.

## Approach

- **Fixed words only.** The agent says the disclaimer, the deterministic planner's question templates (mdrkit), the read-back template, the no-advice reply, the escalation script and the closing. No model writes what the agent says.
- **Models only extract.** After each answer a model returns the value for the fact just asked and the shortest quote that states it. The grounding verifier keeps the value only when the quote is in the caller's words, the evidence times match the speech-to-text word timings and the value can be read from the quote (identifiers and dates are checked). Anything else is marked unsupported and asked again, at most twice.
- **Guards.** A negation-aware distress-phrase guard runs on every caller turn and triggers the escalation script; an advice request gets the no-advice reply. Identifiers are read back for confirmation; a correction clears the fact.
- **Audio path.** Piper speaks both sides (public-domain-trained voices, pinned and checksummed); faster-whisper (CPU, int8) transcribes the caller with word timestamps; extraction and grounding work from that transcription. Stage timings are recorded per turn.
- **Evaluation.** Speech: WER over synthetic caller replies and critical-token accuracy for lot, serial and model numbers, scored apart from WER. Dialogue: seeded scenario cards, a simulated caller that answers only from its hidden card and comes from a different model family than the extractor; scores are critical-fact capture, turns, unnecessary questions, advice requests and replies, agent words outside the fixed texts, escalation on emergency cards and false escalation on the others, and missed reportable calls under the rule engine.
- **Interfaces.** The `voice` CLI. A live telephony adapter is an owner step: no phone number or public endpoint exists in this build.

## Budgets

- Model time: 3 hours on the build laptop CPU.
- Latency: a turn (caller heard, extraction, next line spoken) under 5 seconds p95 would suit a phone call; on this CPU the extraction call dominates and the measured value is reported as it is.
- Error: no agent words outside the fixed texts; no missed escalation on emergency cards.

## Alternatives rejected

- Pipecat or LiveKit Agents: both are capable frameworks; a demonstration with file-based audio and a deterministic planner needs neither, and the fixed-words rule is easier to show in plain code.
- A model that writes the agent's questions: flexible, but it can drift into advice and cannot be checked against a fixed list.
- Kokoro TTS: permissive weights, but it also loads GPL phonemiser code and part of its training audio has undisclosed provenance; Piper with public-domain voices is cleaner.

## Risks

- Synthetic speech is cleaner than a real phone line; WER here understates real error.
- The distress-phrase guard is a list; a caller who describes an emergency in other words relies on the planner's first question.
- Small local extractors miss facts; missed facts are asked again or left for the reviewer, never guessed.
