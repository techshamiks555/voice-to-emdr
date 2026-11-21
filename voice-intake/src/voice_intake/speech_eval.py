"""Speech eval: synthetic caller replies spoken by Piper, transcribed by faster-whisper.

The replies come from mdrkit's scripted calls for seeded scenario cards, so every
reference text is known exactly. Each reply that carries an identifier (lot, serial or
model number) is also scored for critical-token accuracy. Stage timings are recorded per
utterance: synthesis time, transcription time and the audio's own length.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from mdrkit.synthetic import ScenarioCard, simulate_call
from voice_intake.speech import Listener, Speaker
from voice_intake.wer import identifier_found, utterance_edits

ID_FIELDS = ("lot_number", "serial_number", "model_number")


@dataclass(frozen=True)
class Item:
    card_id: str
    utterance_id: str
    text: str
    identifiers: tuple[str, ...]


def caller_items(cards: list[ScenarioCard]) -> Iterator[Item]:
    for card in cards:
        call = simulate_call(card)
        ids = [getattr(card, f) for f in ID_FIELDS]
        for u in call.transcript.utterances:
            if u.speaker != "caller" or u.text.startswith("Yes, that"):
                continue
            present = tuple(i for i in ids if identifier_found(i, u.text))
            yield Item(card.card_id, u.utterance_id, u.text, present)


def run_item(item: Item, speaker: Speaker, voice: str, listener: Listener) -> dict[str, Any]:
    audio = speaker.say(item.text)
    heard = listener.hear(audio.wav)
    e = utterance_edits(item.text, heard.text)
    return {
        "card_id": item.card_id,
        "utterance_id": item.utterance_id,
        "synthetic": True,
        "voice": voice,
        "reference": item.text,
        "hypothesis": heard.text,
        "substitutions": e.substitutions,
        "deletions": e.deletions,
        "insertions": e.insertions,
        "reference_words": e.reference_words,
        "identifiers": [
            {"value": i, "found": identifier_found(i, heard.text)} for i in item.identifiers
        ],
        "audio_seconds": audio.seconds,
        "tts_seconds": audio.synth_seconds,
        "stt_seconds": heard.stt_seconds,
        "audio_sha256": hashlib.sha256(audio.wav).hexdigest(),
        "words_timed": len(heard.words),
    }
