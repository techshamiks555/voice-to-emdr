"""Call transcripts with per-word timings from speech-to-text."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Word(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)


class Utterance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    utterance_id: str
    speaker: Literal["agent", "caller"]
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str
    words: list[Word] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ordered(self) -> Utterance:
        if self.end_ms < self.start_ms:
            raise ValueError("utterance ends before it starts")
        for w in self.words:
            if w.end_ms < w.start_ms:
                raise ValueError(f"word {w.text!r} ends before it starts")
        return self


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str
    synthetic: bool = True
    audio_sha256: str | None = None
    utterances: list[Utterance]

    def by_id(self) -> dict[str, Utterance]:
        return {u.utterance_id: u for u in self.utterances}

    def caller_text(self) -> str:
        return "\n".join(u.text for u in self.utterances if u.speaker == "caller")


_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def normalize_tokens(text: str) -> list[str]:
    """Lowercase word tokens with punctuation and accents removed, for quote matching."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return _TOKEN.findall(folded)
