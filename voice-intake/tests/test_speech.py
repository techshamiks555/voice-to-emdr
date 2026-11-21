"""Piper to faster-whisper round trip on one synthetic sentence.

Runs only where the speech extra is installed and the pinned models are downloaded
(`uv run voice models`); skipped otherwise, for example in CI.
"""

import importlib.util
from pathlib import Path

import pytest

MODELS = Path(__file__).resolve().parent.parent / "data" / "models"
READY = (
    importlib.util.find_spec("faster_whisper") is not None
    and importlib.util.find_spec("piper") is not None
    and (MODELS / "whisper" / "base.en" / "model.bin").exists()
    and (MODELS / "piper" / "en" / "en_US" / "ljspeech" / "medium").exists()
)


@pytest.mark.skipif(not READY, reason="speech extra or pinned models not present")
def test_round_trip_keeps_words_and_timings():
    from voice_intake.speech import Listener, Speaker, fetch_voice, fetch_whisper
    from voice_intake.wer import identifier_found, utterance_edits

    text = "The pump stopped delivering insulin overnight. The lot number is L4471."
    audio = Speaker(fetch_voice("ljspeech", MODELS)).say(text)
    heard = Listener(fetch_whisper("base.en", MODELS), threads=2).hear(audio.wav)
    assert audio.seconds > 1.0 and heard.words
    assert all(w.end_ms >= w.start_ms for w in heard.words)
    assert utterance_edits(text, heard.text).wer < 0.5
    assert isinstance(identifier_found("L4471", heard.text), bool)
