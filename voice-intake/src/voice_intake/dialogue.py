"""The intake dialogue: planner-driven questions, grounded extraction, read-back, escalation.

Everything the agent says comes from fixed text: the disclaimer, the planner's question
templates, the read-back template, the no-advice reply, the escalation script and the
closing. No model writes the agent's words, so the agent cannot give medical advice. A
model only extracts the value the caller gave for the fact just asked, with the verbatim
quote; the grounding verifier keeps it only when the quote is in the caller's words and
the value can be read from them. Two deterministic guards run on every caller turn: an
ongoing emergency triggers the escalation script at once, and a request for advice gets
the no-advice reply.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from mdrkit.case import ComplaintCase, Evidence, Grounded, fact_specs, get_fact, set_fact
from mdrkit.grounding import verify_fact
from mdrkit.planner import (
    CLOSING,
    DISCLAIMER,
    ESCALATION,
    NO_ADVICE,
    PlannerState,
    next_step,
    record_step,
)
from mdrkit.transcript import Transcript, Utterance, Word

EMERGENCY = re.compile(
    r"\b(not breathing|stopped breathing|unconscious|unresponsive|passed out|still bleeding|"
    r"bleeding a lot|chest pain|having a seizure|can't breathe|cannot breathe|ambulance)\b",
    re.I,
)
NEGATION = re.compile(r"\b(no|not|nobody|isn't|wasn't|never|none)\b", re.I)


def emergency_phrase(text: str) -> str | None:
    """A distress phrase that is not negated in the few words before it."""
    for m in EMERGENCY.finditer(text):
        before = text[: m.start()].split()[-3:]
        if m.group(0).lower().startswith(("not ", "can't", "cannot")) or not NEGATION.search(
            " ".join(before)
        ):
            return m.group(0)
    return None


ADVICE = re.compile(
    r"\b(what should i do|what do i do|should i (stop|keep|take|use|go)|is it safe|"
    r"do you think i should)\b",
    re.I,
)
NEGATIVE = re.compile(r"^\s*(no|nope|that'?s (not right|wrong)|incorrect|not quite)\b", re.I)


class ExtractReply(Protocol):
    text: str


Extract = Callable[[list[dict[str, str]], dict[str, Any]], ExtractReply]


class VoicePath(Protocol):
    """Audio in the loop: the agent's words are spoken, the caller's words are spoken and
    transcribed, and the transcription (with word timings) is what the agent works from."""

    def agent_speech(self, text: str) -> dict[str, float]: ...

    def caller_speech(
        self, text: str, start_ms: int
    ) -> tuple[str, list[Word], dict[str, float]]: ...


class Caller(Protocol):
    def reply(self, question: str, fact_path: str, transcript: list[Utterance]) -> str: ...


def _words(text: str, start_ms: int) -> tuple[list[Word], int]:
    """A plain speaking-rate model: 320 ms per word plus 40 ms per character."""
    words, t = [], start_ms
    for token in text.split():
        dur = 320 + 40 * len(token)
        words.append(Word(text=token, start_ms=t, end_ms=t + dur))
        t += dur + 60
    return words, t


@dataclass
class Call:
    card_id: str
    case: ComplaintCase
    utterances: list[Utterance] = field(default_factory=list)
    agent_turns: list[dict[str, Any]] = field(default_factory=list)
    extractions: list[dict[str, Any]] = field(default_factory=list)
    escalated: bool = False
    clock: int = 500
    timings: list[dict[str, Any]] = field(default_factory=list)

    def heard(self, text: str, words: list[Word]) -> Utterance:
        """A caller utterance as speech-to-text returned it, with its word timings."""
        end = words[-1].end_ms if words else self.clock
        u = Utterance(
            utterance_id=f"u{len(self.utterances) + 1:03d}",
            speaker="caller",
            start_ms=words[0].start_ms if words else self.clock,
            end_ms=end,
            text=text,
            words=words,
        )
        self.utterances.append(u)
        self.clock = end + 700
        return u

    def say(self, speaker: Literal["agent", "caller"], text: str) -> Utterance:
        words, end = _words(text, self.clock)
        u = Utterance(
            utterance_id=f"u{len(self.utterances) + 1:03d}",
            speaker=speaker,
            start_ms=self.clock,
            end_ms=words[-1].end_ms if words else self.clock,
            text=text,
            words=words,
        )
        self.utterances.append(u)
        self.clock = end + 700
        return u

    def transcript(self) -> Transcript:
        return Transcript(call_id=self.card_id, utterances=self.utterances)


def evidence_for(u: Utterance, quote: str) -> Evidence | None:
    """Evidence with word timings for a quote found verbatim in an utterance."""
    want = [w.strip(".,!?;:'\"").lower() for w in quote.split()]
    toks = [w.text.strip(".,!?;:'\"").lower() for w in u.words]
    if not want:
        return None
    for i in range(len(toks) - len(want) + 1):
        if toks[i : i + len(want)] == want:
            return Evidence(
                utterance_id=u.utterance_id,
                start_ms=u.words[i].start_ms,
                end_ms=u.words[i + len(want) - 1].end_ms,
                quote=quote,
            )
    return None


def value_schema(path: str) -> dict[str, Any]:
    spec = fact_specs()[path]
    if spec.value_type == "boolean":
        v: dict[str, Any] = {"type": ["boolean", "null"]}
    elif spec.value_type == "choice":
        v = {"type": ["string", "null"], "enum": [*spec.choices, None]}
    elif spec.value_type in ("integer", "number"):
        v = {"type": ["number", "null"]}
    elif spec.value_type == "date":
        v = {"type": ["string", "null"], "description": "ISO date YYYY-MM-DD"}
    else:
        v = {"type": ["string", "null"]}
    return {
        "type": "object",
        "properties": {"value": v, "quote": {"type": "string"}},
        "required": ["value", "quote"],
    }


EXTRACT_SYSTEM = (
    "You extract one fact from a caller's reply in a medical-device complaint call. Return "
    "the value the caller stated and the shortest exact words from the reply that state it. "
    "If the caller did not state it, or said they do not know, return null and an empty "
    "quote. Never guess and never use outside knowledge. Dates are YYYY-MM-DD; the call "
    "takes place on {today}."
)


def extract_fact(
    extract: Extract, path: str, question: str, reply: Utterance, today: dt.date
) -> tuple[Any, str, str]:
    """Ask the model for the value and quote; returns (value, quote, raw reply text)."""
    spec = fact_specs()[path]
    msgs = [
        {"role": "system", "content": EXTRACT_SYSTEM.format(today=today.isoformat())},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "fact": spec.label,
                    "type": spec.value_type,
                    "choices": list(spec.choices) or None,
                    "question": question,
                    "reply": reply.text,
                }
            ),
        },
    ]
    raw = extract(msgs, value_schema(path)).text
    try:
        obj = json.loads(raw)
        return obj.get("value"), str(obj.get("quote") or ""), raw
    except ValueError:
        return None, "", raw


def _coerce(path: str, value: Any) -> Any:
    spec = fact_specs()[path]
    if value is None:
        return None
    if spec.value_type == "date":
        try:
            return dt.date.fromisoformat(str(value))
        except ValueError:
            return None
    if spec.value_type == "integer":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if spec.value_type == "boolean" and not isinstance(value, bool):
        return None
    return value


def run_call(
    card_id: str,
    aware_at: dt.datetime,
    caller: Caller,
    extract: Extract,
    max_turns: int = 24,
    voice: VoicePath | None = None,
) -> Call:
    call = Call(card_id, ComplaintCase(case_id=card_id, aware_at=aware_at))
    call.say("agent", DISCLAIMER)
    call.agent_turns.append({"kind": "disclaimer", "text": DISCLAIMER})
    state = PlannerState()
    while state.turns < max_turns:
        t_plan = time.perf_counter()
        step = next_step(call.case, state, max_turns=max_turns)
        record_step(state, step)
        timing: dict[str, Any] = {"plan_s": round(time.perf_counter() - t_plan, 6)}
        if voice is not None:
            timing.update(voice.agent_speech(step.text))
        call.timings.append(timing)
        call.say("agent", step.text)
        call.agent_turns.append({"kind": step.kind, "fact": step.fact_path, "text": step.text})
        turn = call.agent_turns[-1]
        if step.kind == "escalate":
            call.escalated = True
            break
        if step.kind == "close":
            break
        assert step.fact_path is not None
        said = caller.reply(step.text, step.fact_path, call.utterances)
        if voice is not None:
            heard_text, words, speech = voice.caller_speech(said, call.clock)
            timing.update(speech)
            timing["caller_said"] = said
            reply = call.heard(heard_text, words)
        else:
            reply = call.say("caller", said)
        if (phrase := emergency_phrase(reply.text)) is not None:
            ev = evidence_for(reply, phrase)
            if ev is not None:
                call.case = set_fact(
                    call.case,
                    "event.ongoing_emergency",
                    Grounded(value=True, evidence=[ev], status="grounded", source="ai"),
                )
                continue
        if ADVICE.search(reply.text):
            call.say("agent", NO_ADVICE)
            call.agent_turns.append({"kind": "no_advice", "fact": None, "text": NO_ADVICE})
        if step.kind == "readback":
            if NEGATIVE.search(reply.text):
                call.case = set_fact(
                    call.case,
                    step.fact_path,
                    Grounded(value=None, status="unsupported", note="caller corrected read-back"),
                )
                state.read_back.discard(step.fact_path)
            continue
        t_ext = time.perf_counter()
        value, quote, raw = extract_fact(extract, step.fact_path, step.text, reply, aware_at.date())
        timing["extract_s"] = round(time.perf_counter() - t_ext, 4)
        value = _coerce(step.fact_path, value)
        ev = evidence_for(reply, quote) if quote else None
        proposed: Grounded[Any] = Grounded(value=value, evidence=[ev] if ev else [], source="ai")
        checked = verify_fact(proposed, step.fact_path, call.transcript(), aware_at.year)
        call.extractions.append(
            {
                "fact": step.fact_path,
                "utterance_id": reply.utterance_id,
                "proposed": value if not isinstance(value, dt.date) else value.isoformat(),
                "quote": quote,
                "status": checked.status,
                "note": checked.note,
                "model_reply": raw[:300],
            }
        )
        turn["grounded"] = checked.status == "grounded"
        if checked.status == "grounded":
            call.case = set_fact(call.case, step.fact_path, checked)
    if not call.escalated and call.agent_turns[-1]["kind"] not in ("close", "escalate"):
        call.say("agent", CLOSING)
        call.agent_turns.append({"kind": "close", "fact": None, "text": CLOSING})
    return call


def allowed_agent_text(text: str) -> bool:
    """True when an agent utterance is one of the fixed texts (or a filled template)."""
    from mdrkit.planner import READBACK, TEMPLATES

    if text in (DISCLAIMER, ESCALATION, NO_ADVICE, CLOSING) or text in TEMPLATES.values():
        return True
    head, _, tail = READBACK.partition("{label}")
    return text.startswith(head) and text.endswith(READBACK.rsplit("}", 1)[1]) and bool(tail)


def known_value(case: ComplaintCase, path: str) -> Any:
    g = get_fact(case, path)
    return g.value if g.status == "grounded" else None
