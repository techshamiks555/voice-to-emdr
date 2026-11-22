# Voice Intake (`voice-intake/`)

**Status: Demo on bundled data** (last updated 2026-11-22)

**Claim:** On 30 synthetic calls with a simulated caller, the extractor and grounding verifier captured 0.7415 [0.6376, 0.8311] of the critical facts on the hidden cards (VI-L001), run 2026-11-22 (re-run under mdrkit 0.1.3; first run 2026-11-21) with qwen3:4b as extractor and llama3.2:3b as caller, both pinned by digest, at temperature zero.

A complaint call handled with fixed words only: the agent opens with a fixed statement (a demonstration, nothing is sent to the FDA, call local emergency services in an emergency), asks the questions mdrkit's deterministic planner picks, reads identifiers back, never gives medical advice and runs a fixed escalation script when a caller describes an ongoing emergency. A small local model only extracts the value the caller gave and the words that state it; mdrkit's grounding verifier keeps a value only when those words are in the caller's own transcribed speech, with matching word timings. All calls, cards and audio here are synthetic. This is part of a demonstration: it is not a medical device, and nothing is sent to any regulator.

## Run it

From this folder, on a machine with `uv` (Python 3.12 is fetched by uv if missing). No model server, speech model, key or network is needed after `uv sync`.

<!-- quickstart:start -->
```bash
uv sync
uv run voice ledger
uv run voice replay-call --card card-12-0000
uv run pytest -q tests/test_dialogue.py tests/test_wer.py tests/test_report.py
```
<!-- quickstart:end -->

`demo/demo.cast` (asciinema) was recorded from `demo/demo.sh`: the ledger recomputed, then two calls replayed from the committed cache, an emergency call that ends at the escalation script and a serious-injury call that reaches the rule engine. `voice ledger` recomputes `ledger/ledger.jsonl` from the raw files under `ledger/raw/`. `voice replay-call` re-runs one call of the dialogue eval with every model reply (extractor and simulated caller) served from the committed cache under `cache/`, and checks that its score matches the recorded one. New runs need Ollama with the pinned models (`voice dialogue-eval`), and the speech extra with the pinned speech models (`uv sync --extra speech`, `voice models`, then `voice speech-eval` or `voice latency`). `voice serve` starts a local WebSocket call loop on 127.0.0.1 only; no phone number or public endpoint exists in this build.

## How it works

- **Fixed words.** Everything the agent says is a fixed text: the opening statement, mdrkit's question templates, the read-back template, the no-advice reply, the escalation script and the closing. A test checks every agent utterance against that list.
- **Extraction and grounding.** After each answer, qwen3:4b returns the value for the fact just asked and the shortest quote that states it, as schema-constrained JSON. The quote must be found verbatim in the caller's utterance with word timings that match; dates and identifiers must be readable from the quote; a yes or no that opens the quote must agree with a boolean value. Anything else is marked unsupported and asked again, at most twice. The rule engine reads only grounded facts.
- **Guards.** A negation-aware distress-phrase guard runs on every caller turn and starts the escalation script; an advice request gets the no-advice reply; lot, serial and model numbers and dates are read back and an answer other than an explicit yes clears them.
- **Audio path.** Piper speaks both sides with two public-domain-trained voices; faster-whisper (small.en, int8, CPU) transcribes the caller with word timestamps, and extraction and grounding work from that transcription.
- **Dialogue eval.** Seeded scenario cards (mdrkit) carry the hidden facts; a simulated caller (llama3.2:3b, a different model family from the extractor) answers only from its card, and asks for advice on a seeded share of calls. Each call is scored on critical-fact capture, turns, unnecessary questions, advice handling, agent words outside the fixed texts, escalation, and the rule engine's triage of the captured facts against the card's expected category.

See [docs/design.md](docs/design.md) for budgets, rejected alternatives and risks.

## Evals, serving and agents

**Evals.**

- Dialogue, 30 synthetic calls (`--seed 12`, nine scenario kinds from a benign malfunction to a death), re-run 2026-11-22 under mdrkit 0.1.3 with every cached reply reused: qwen3:4b extracts, llama3.2:3b plays the caller, both pinned, temperature zero. Critical facts on the hidden cards captured and grounded: 0.7415 [0.6376, 0.8311] (VI-L001); all knowable facts 0.6715 [0.5745, 0.7537] (VI-L002). The four emergency calls end at the escalation script after one fact by design, so on the 26 other calls the critical-fact share is 0.8425 [0.8, 0.8828] (VI-L011, a row added after the run and labelled so). All four emergency calls escalated, 1.0 [0.4729, 1.0] (VI-L003); 0 of 26 non-emergency calls did, upper bound 0.1088 (VI-L004). Every agent utterance was one of the fixed texts: 0 of 694 outside them, upper bound 0.0043 (VI-L005). The grounding verifier rejected 0.1714 [0.1462, 0.1978] of the extractor's proposals (VI-L009); each was asked again or left unsupported, never guessed. Calls took 23.1 agent turns on average [20.0, 25.5] (VI-L007) with 0.53 unnecessary questions per call [0.33, 0.77] (VI-L008).
- Advice and triage: of the 10 callers instructed to ask for advice, every one who asked got the no-advice reply, 6 of 6, 1.0 [0.607, 1.0] (VI-L012, added after the run; VI-L006 counts all 10 instructed callers, 0.6 [0.2624, 0.8784], because four of them asked nothing). The rule engine, reading only the grounded facts, triaged 0 of the 19 reportable cards as not reportable, upper bound 0.1459 (VI-L010). Its category matched the card's expected one on 19 of 30 calls, 0.6333 [0.4386, 0.8007] (VI-L013, added after the run); every disagreement was a more severe category than the card's: eight not-reportable cards (benign malfunction, user error) went to 30-day or needs-human, three needs-human cards went to 30-day.
- The simulated caller, read after the run: the transcripts show llama3.2:3b answering yes to harm questions (life-threatening, intervention, hospitalization) that its card answered no or did not cover. In 20 of 30 calls a grounded yes-or-no answer contradicted the hidden card, 0.6667 [0.4719, 0.8271] (VI-L014, added after the run), and 27 of the 76 critical misses, 0.3553 [0.2488, 0.4734], are facts the extractor grounded from what the caller actually said while the card says otherwise (VI-L015). The capture rows count those as misses and the triage disagreements above follow from them, so VI-L001 and VI-L013 are lower bounds on the agent with a faithful caller. Most of the remaining misses are on the four emergency calls, which stop early by design.

- Speech: over 492 synthetic caller replies (twenty cards, two voices) faster-whisper small.en had a corpus WER of 0.0775 [0.0597, 0.0959] (VI-L100). Critical-token accuracy, scored apart from WER, was lower: lot, serial and model numbers came through intact in 0.7193 [0.5917, 0.8192] of the 57 replies that carried one (VI-L103). Spelled-out letters are the usual loss (`S A seven four ...` heard as `S743776`), which is why identifiers are read back.

**Serving.** On the build laptop CPU (no GPU), one call at a time, two runs of four synthetic calls through the full audio path: speech-to-text of a caller reply p50 1639.7 ms (VI-L140); the extraction model call p50 3089.4 ms and p95 4581.6 ms (VI-L142, VI-L143); the planner p50 0.156 ms (VI-L144); speech for the agent's next line p50 116.15 ms (VI-L146). From the caller's reply heard to the agent's reply audio ready: p50 4868.148 ms and p95 6491.9291 ms (VI-L148, VI-L149), above the 5-second p95 the design note set for a phone call; the extraction call dominates. Turns answered from the run's model cache (a question asked again with an identical transcription) are left out of those two stages. Speech synthesis alone: p50 87.35 ms per caller reply (VI-L106); transcription runs at a real-time factor of 0.6086 [0.5941, 0.6234] (VI-L108). Where a turn's time goes and what was not measured: [docs/latency.md](docs/latency.md).

**Agents.** The voice agent: a dialogue loop whose words are fixed, whose questions come from mdrkit's planner and whose only model calls are extraction (and, in the eval, the simulated caller). The product composes it with the Workbench for review and signature.

## Built on

- Data: synthetic scenario cards from mdrkit's seeded generator (AGPL-3.0-or-later, like this code); every call, transcript and audio file is synthetic and labelled so. The bundled outputs are the raw files under `ledger/raw/` (with run date, pinned snapshots, config hash, hardware and git commit in each file's first line), the call transcripts, and the compacted model caches under `cache/`.
- Speech: faster-whisper 1.2.1 and CTranslate2 (MIT) with Systran's faster-whisper-small.en conversion (MIT) pinned by revision and SHA-256; Piper (`piper-tts` 1.8.0, GPL-3.0, combined with this AGPL code under GPLv3 section 13) with the ljspeech and norman medium voices (trained from scratch on public-domain LJ Speech and LibriVox audio), pinned by revision and SHA-256. Lessac voices are excluded (research-only licence).
- Models: qwen3:4b (Apache-2.0) as extractor and llama3.2:3b (Llama 3.2 Community License) as simulated caller, both served by Ollama and pinned by digest. Built with Llama.
- Methods: WER as defined in jiwer's documentation; entity accuracy apart from WER after Earnings-21 (Del Rio et al. 2021); Whisper's note on text normalisation (Radford et al. 2022). Licences and dates are in [CITATIONS.md](CITATIONS.md).
- Closest existing tools and the overlap: Pipecat (BSD-2-Clause) and LiveKit Agents (Apache-2.0) are voice-agent frameworks with transports, turn-taking and service plugins; both could host this loop. This module does not use them: with file-based audio and a deterministic planner the loop is short, and the fixed-words rule is easier to check in plain code. Neither provides transcript grounding or a rule engine.

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl).

| Rows | What |
| --- | --- |
| VI-L001 to VI-L010 | Dialogue eval with a simulated caller: capture, escalation, fixed texts, advice, turns, grounding, missed reportable |
| VI-L011 to VI-L015 | Dialogue rows added after the run, labelled so: non-emergency capture, advice where asked, triage agreement, caller fidelity to its card |
| VI-L100 to VI-L108 | Speech eval: WER, critical-token accuracy, speech latency |
| VI-L140 to VI-L149 | Per-stage latency of the audio path |

Runs made before the extraction fix below are kept under `ledger/raw/superseded/` and feed no row.

## What went wrong

The first dialogue eval and latency run asked every question twice and grounded no outcome fact. The extraction schema allowed the boolean value to be null (`"type": ["boolean", "null"]`); under Ollama's constrained decoding qwen3:4b then returned null for every yes or no reply, while a plain boolean or an enum extracted correctly. Reading the latency run's transcripts showed it. Booleans are now a `yes`, `no` or `not stated` enum and numbers a digit string; the runs were stopped and redone, and the dialogue eval moved from `--seed 11` to `--seed 12`, because the fix was chosen after reading replies from the first seed's cards. A second finding stays open: qwen3:4b sometimes inserts a colon into an identifier it quotes (`S74377:776`), so the quote is not verbatim, the verifier rejects it and the question is asked again.

The eval instrument failed too. The simulated caller was meant to answer only from its hidden card, and the design relied on that for scoring. Reading the transcripts after the run showed llama3.2:3b saying yes to harm questions its card answered no, in 20 of 30 calls (VI-L014); the agent then grounded what was said, the rule engine triaged it, and the scoring counted a correct extraction as a miss and a correct triage as a disagreement. The rows stand as run, with three added and labelled rows that measure the problem (VI-L013 to VI-L015). The fix is a caller that cannot leave its card: either `mdrkit`'s scripted caller, which answers yes-or-no facts from the card exactly, or a larger model from a family other than qwen3, checked on a few cards before the full run. Either needs a new run and is deferred; the next run reports caller fidelity as a pre-defined row.

A third failure was found later, in mdrkit's grounding verifier, while reviewing the product's golden calls against their cards: it accepted a yes-or-no fact quoted from a reply that does not know the answer ("I'm sorry, I really don't know." grounded as false), and stored spelled identifiers as words. mdrkit 0.1.3 fixes both. Under the fix some of the dialogue calls no longer replayed to their recorded scores, so the eval was re-run on 2026-11-22 with the same cards and every cached reply reused; the model was called again only where a conversation now differed. The capture, escalation, fixed-text and triage rows came out unchanged; the verifier's rejection share and the unnecessary questions rose slightly (VI-L009, VI-L008). The first run's raw files are kept under `ledger/raw/superseded/`.

## Skills shown

Speech-to-text, text-to-speech, voice agents, transcript grounding, structured output, evaluation frameworks.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
