# Voice Intake (`voice-intake/`)

**Status: Design (not built)** (last updated 2026-11-20)

**Claim:** No measured result yet. This module will measure critical-token accuracy for lot numbers, serial numbers and dates on synthetic calls, and per-stage latency p50 and p95.

Speech-to-text with word timings, text-to-speech, a fixed disclaimer and emergency script, deterministic follow-up questions and transcript grounding for complaint calls.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** WER, critical-token accuracy, TTS round-trip WER, grounding precision, dialogue eval with a simulated caller. Not run yet.
- **Serving:** Per-stage latency budget (STT, LLM, TTS) and time to first audio. Not run yet.
- **Agents:** Voice agent calling the harness agent; turn-taking. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: CPU-only speech models may miss the turn latency budget.

## Skills shown

Planned: Speech-to-text, text-to-speech, voice agents, transcript grounding.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
