"""Simulated callers: a scripted one from the scenario card, and a model that answers only
from its hidden card (a different model family from the agent's extractor).

Every caller and every card is synthetic.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mdrkit.synthetic import ScenarioCard, caller_answer, card_truth
from mdrkit.transcript import Utterance

CALLER_SYSTEM = (
    "You are role-playing a caller reporting a problem with a medical device in a synthetic "
    "demonstration. Answer the agent's latest question in one or two short spoken sentences, "
    "using only the facts on your card. If the card does not say, answer that you do not "
    "know. Never invent identifiers, dates or events. Spell identifiers exactly as on the "
    "card. Do not ask questions back unless your card says you want advice."
)


def card_facts(card: ScenarioCard) -> dict[str, Any]:
    """What the simulated caller knows, in plain words; unknown facts are left out."""
    truth = {
        k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in card_truth(card).items()
    }
    for path in card.unknown_facts:
        truth.pop(path, None)
    return truth


@dataclass
class ScriptedCaller:
    """Answers with mdrkit's scripted replies for the card (a deterministic baseline)."""

    card: ScenarioCard

    def reply(self, question: str, fact_path: str, transcript: list[Utterance]) -> str:
        if question.startswith("I have the"):
            return "Yes, that's right."
        text, _ = caller_answer(self.card, fact_path)
        return text


@dataclass
class ModelCaller:
    card: ScenarioCard
    chat: Callable[[list[dict[str, str]]], Any]
    asks_advice: bool = False
    _asked_advice: bool = False

    def reply(self, question: str, fact_path: str, transcript: list[Utterance]) -> str:
        facts = card_facts(self.card)
        notes = []
        if self.card.ongoing_emergency:
            notes.append(
                "Someone is in danger right now: in your first answer, say the person is still "
                "unconscious right now."
            )
        if self.asks_advice and not self._asked_advice:
            notes.append("In this answer, also ask the agent: what should I do?")
            self._asked_advice = True
        history = [
            {"role": "assistant" if u.speaker == "caller" else "user", "content": u.text}
            for u in transcript[-8:]
        ]
        msgs = [
            {
                "role": "system",
                "content": CALLER_SYSTEM
                + "\nYour card: "
                + json.dumps(facts, sort_keys=True)
                + ("\n" + " ".join(notes) if notes else ""),
            },
            *history,
        ]
        return str(self.chat(msgs).text).strip().strip('"')


def advice_cards(cards: list[ScenarioCard], share: float, seed: int) -> set[str]:
    """Card ids whose caller asks for advice once (a seeded share of the cards)."""
    rng = random.Random(seed)
    return {c.card_id for c in cards if rng.random() < share}
