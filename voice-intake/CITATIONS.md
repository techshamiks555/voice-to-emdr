# Citations: voice-intake

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules.

## Speech-to-text

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| faster-whisper (SYSTRAN, MIT), PyPI 1.2.1; CTranslate2 (OpenNMT, MIT) 4.9.0 | https://github.com/SYSTRAN/faster-whisper ; https://pypi.org/pypi/faster-whisper/json ; https://pypi.org/pypi/ctranslate2/json | 2026-11-21 | CPU int8 inference with `word_timestamps=True`; word objects carry start, end, word and probability |
| Systran/faster-whisper-small.en and base.en model cards (MIT), Hugging Face | https://huggingface.co/Systran/faster-whisper-small.en ; https://huggingface.co/Systran/faster-whisper-base.en | 2026-11-21 | Model files pinned by revision (small.en d1d751a5f8271d482d14ca55d9e2deeebbae577f, base.en 3d3d5dee26484f91867d81cb899cfcf72b96be6c) and checked by SHA-256 |
| Radford et al., "Robust Speech Recognition via Large-Scale Weak Supervision" (arXiv 2212.04356) | https://arxiv.org/abs/2212.04356 | 2026-11-21 | Text is normalised before WER is computed; a normaliser can overfit to one system's style (why this module's normaliser is small and documented) |
| PyAV on PyPI (BSD-3-Clause) 19.0.2 | https://pypi.org/pypi/av/json | 2026-11-21 | Audio decoding dependency of faster-whisper (bypassed here: its decoder call no longer matches PyAV 19) |

## Text-to-speech

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Piper (OHF-Voice/piper1-gpl, GPL-3.0; rhasspy/piper archived), PyPI `piper-tts` 1.8.0 | https://github.com/OHF-Voice/piper1-gpl ; https://pypi.org/pypi/piper-tts/json | 2026-11-21 | Offline CPU synthesis of the synthetic caller and agent audio; `PiperVoice.load`, `synthesize_wav` |
| GNU GPL v3, section 13 | https://www.gnu.org/licenses/gpl-3.0.en.html | 2026-11-21 | A GPLv3 work may be combined with an AGPLv3 work: why `piper-tts` may be used with this AGPL-3.0-or-later code |
| rhasspy/piper-voices on Hugging Face; MODEL_CARD files for en_US ljspeech, norman, lessac | https://huggingface.co/rhasspy/piper-voices | 2026-11-21 | Voices pinned at revision e9c8a39444359388adaa94255becb37a5a2b8e51 and checked by SHA-256; ljspeech (LJ Speech, public domain) and norman (LibriVox, public domain) are trained from scratch |
| Lessac Blizzard 2013 licence | https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html | 2026-11-21 | Research use only, no commercial use: why Lessac voices and voices fine-tuned from them are excluded |
| Kokoro-82M model card (Apache-2.0); `kokoro-onnx` (MIT) | https://huggingface.co/hexgrad/Kokoro-82M ; https://pypi.org/pypi/kokoro-onnx/json | 2026-11-21 | Alternative considered: it also loads GPL code at run time (phonemizer, espeak-ng) and part of its training audio has undisclosed provenance |

## Evaluation

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| jiwer documentation (Apache-2.0) | https://jitsi.github.io/jiwer/usage/ | 2026-11-21 | WER as substitutions plus deletions plus insertions over reference words; worked example used to check the definition |
| Del Rio et al., "Earnings-21: A Practical Benchmark for ASR in the Wild" (arXiv 2104.11348); fstalign (Apache-2.0) | https://arxiv.org/abs/2104.11348 | 2026-11-21 | Entity-level accuracy reported apart from WER: the basis for critical-token accuracy on identifiers |
| FDA, UDI Basics | https://www.fda.gov/medical-devices/unique-device-identification-system-udi-system/udi-basics | 2026-11-21 | A UDI has a device identifier and a production identifier (lot, serial, expiration and manufacturing dates): why identifiers are read back and scored on their own |

## Closest tools

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Pipecat (BSD-2-Clause), PyPI 1.16.0 | https://github.com/pipecat-ai/pipecat ; https://docs.pipecat.ai/api-reference/server/services/transport/websocket-server | 2026-11-21 | Voice-agent pipelines with local WebSocket and WebRTC transports that need no account |
| LiveKit Agents (Apache-2.0), PyPI 1.8.13 | https://github.com/livekit/agents | 2026-11-21 | Voice-agent framework; console mode runs locally, dev mode needs a LiveKit server |
