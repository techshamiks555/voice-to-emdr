"""Speech: synthetic caller audio (Piper) and transcription with word timings (faster-whisper).

Model files are downloaded from Hugging Face at pinned revisions and checked against
their SHA-256 before use; they live under ``data/models/`` and are never committed.
Voices are chosen for clean data provenance: ``en_US-ljspeech-medium`` (LJ Speech, public
domain) and ``en_US-norman-medium`` (LibriVox, public domain), both trained from scratch.
The Lessac voices are excluded: their dataset licence allows research use only. All audio
made here is synthetic and is labelled so wherever it is stored.
"""

from __future__ import annotations

import hashlib
import io
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from mdrkit.transcript import Utterance, Word

PIPER_REPO = "rhasspy/piper-voices"
PIPER_REVISION = "e9c8a39444359388adaa94255becb37a5a2b8e51"
VOICES = {
    "ljspeech": (
        "en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx",
        "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22",
    ),
    "norman": (
        "en/en_US/norman/medium/en_US-norman-medium.onnx",
        "b9739443232a80a59c7d18810dd856899bf16a7964725f5ab81ea49b1351cb71",
    ),
}
WHISPER = {
    "small.en": (
        "Systran/faster-whisper-small.en",
        "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
        "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a",
    ),
    "base.en": (
        "Systran/faster-whisper-base.en",
        "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
    ),
}


def speech_snapshot(stt: str) -> str:
    """Snapshot id of the speech stack: every part pinned to a revision, as ledger rows require."""
    repo, revision, _ = WHISPER[stt]
    return (
        f"stt {repo}@{revision} (int8, CPU) + "
        f"tts {PIPER_REPO}@{PIPER_REVISION} (ljspeech and norman medium)"
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelFileError(RuntimeError):
    pass


def fetch_voice(name: str, models: Path) -> Path:
    from huggingface_hub import hf_hub_download

    rel, digest = VOICES[name]
    folder = models / "piper"
    onnx = Path(hf_hub_download(PIPER_REPO, rel, revision=PIPER_REVISION, local_dir=folder))
    hf_hub_download(PIPER_REPO, rel + ".json", revision=PIPER_REVISION, local_dir=folder)
    hf_hub_download(
        PIPER_REPO, rel.rsplit("/", 1)[0] + "/MODEL_CARD", revision=PIPER_REVISION, local_dir=folder
    )
    if sha256_file(onnx) != digest:
        raise ModelFileError(f"{rel}: checksum differs from the pinned value")
    return onnx


def fetch_whisper(size: str, models: Path) -> Path:
    from huggingface_hub import snapshot_download

    repo, revision, digest = WHISPER[size]
    folder = Path(snapshot_download(repo, revision=revision, local_dir=models / "whisper" / size))
    if sha256_file(folder / "model.bin") != digest:
        raise ModelFileError(f"{repo}: model.bin checksum differs from the pinned value")
    return folder


@dataclass
class Synthesized:
    wav: bytes
    seconds: float  # audio duration
    synth_seconds: float  # wall time to synthesise


class Speaker:
    """Piper text-to-speech for one voice."""

    def __init__(self, onnx: Path) -> None:
        from piper import PiperVoice

        self.voice = PiperVoice.load(str(onnx))

    def say(self, text: str) -> Synthesized:
        buf = io.BytesIO()
        t0 = time.perf_counter()
        with wave.open(buf, "wb") as wav:
            self.voice.synthesize_wav(text, wav)
        took = time.perf_counter() - t0
        data = buf.getvalue()
        with wave.open(io.BytesIO(data), "rb") as wav:
            dur = wav.getnframes() / float(wav.getframerate())
        return Synthesized(data, round(dur, 3), round(took, 4))


def pcm16k(wav: bytes) -> np.ndarray:
    """Mono 16 kHz float32 samples from 16-bit PCM WAV bytes (linear resampling)."""
    with wave.open(io.BytesIO(wav), "rb") as w:
        rate, channels = w.getframerate(), w.getnchannels()
        if w.getsampwidth() != 2:
            raise ValueError("expected 16-bit PCM audio")
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    data /= 32768.0
    if rate == 16000 or data.size == 0:
        return data
    n_out = round(data.size * 16000 / rate)
    x_old = np.arange(data.size, dtype=np.float64) / rate
    x_new = np.arange(n_out, dtype=np.float64) / 16000
    return np.interp(x_new, x_old, data).astype(np.float32)


@dataclass
class Heard:
    text: str
    words: list[Word]
    stt_seconds: float


class Listener:
    """faster-whisper on CPU (int8) with word timestamps."""

    def __init__(self, folder: Path, threads: int = 4) -> None:
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            str(folder), device="cpu", compute_type="int8", cpu_threads=threads
        )

    def hear(self, wav: bytes, offset_ms: int = 0) -> Heard:
        t0 = time.perf_counter()
        # Decoded here rather than by faster-whisper: its own decoder calls PyAV with an
        # argument that PyAV 19 no longer accepts.
        segments, _info = self.model.transcribe(
            pcm16k(wav), language="en", beam_size=1, word_timestamps=True, vad_filter=False
        )
        words: list[Word] = []
        texts: list[str] = []
        for seg in segments:
            texts.append(seg.text.strip())
            for w in seg.words or []:
                start = offset_ms + round(w.start * 1000)
                end = max(start, offset_ms + round(w.end * 1000))
                words.append(Word(text=w.word.strip(), start_ms=start, end_ms=end))
        return Heard(" ".join(texts).strip(), words, round(time.perf_counter() - t0, 4))


def heard_utterance(utterance_id: str, heard: Heard, start_ms: int) -> Utterance:
    end = heard.words[-1].end_ms if heard.words else start_ms
    return Utterance(
        utterance_id=utterance_id,
        speaker="caller",
        start_ms=start_ms,
        end_ms=end,
        text=heard.text,
        words=heard.words,
    )


def describe_models(models: Path) -> dict[str, Any]:
    return {
        "piper": {"repo": PIPER_REPO, "revision": PIPER_REVISION, "voices": dict(VOICES)},
        "whisper": {
            k: {"repo": r, "revision": v, "model_bin_sha256": d} for k, (r, v, d) in WHISPER.items()
        },
        "folder": str(models),
    }


class AudioPath:
    """The voice path for a call: Piper speaks both sides, faster-whisper hears the caller."""

    def __init__(self, agent: Speaker, caller: Speaker, listener: Listener) -> None:
        self.agent, self.caller, self.listener = agent, caller, listener

    def agent_speech(self, text: str) -> dict[str, float]:
        audio = self.agent.say(text)
        return {"tts_agent_s": audio.synth_seconds, "agent_audio_s": audio.seconds}

    def caller_speech(self, text: str, start_ms: int) -> tuple[str, list[Word], dict[str, float]]:
        audio = self.caller.say(text)
        heard = self.listener.hear(audio.wav, offset_ms=start_ms)
        timing = {
            "tts_caller_s": audio.synth_seconds,
            "caller_audio_s": audio.seconds,
            "stt_s": heard.stt_seconds,
        }
        return heard.text, heard.words, timing
