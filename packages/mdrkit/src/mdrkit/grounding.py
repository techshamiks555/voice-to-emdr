"""Deterministic grounding verifier.

A proposed fact is grounded only when every piece of its evidence checks out:

1. the utterance exists and was spoken by the caller;
2. the quote, compared as lowercase word tokens without punctuation, appears as one
   contiguous run of the utterance's words (a verbatim match up to case and punctuation);
3. the evidence start and end times match the STT timings of that run of words, within
   ``tolerance_ms``;
4. for identifiers and dates, the value itself can be read from the quote (spoken digits
   and phonetic letters are normalised first), so a model cannot attach a real quote to a
   made-up lot number;
5. a yes-or-no fact is never read from a reply that says the caller does not know, so an
   unknown cannot become a "no".

A grounded identifier given in spoken form ("M X five five seven nine") is stored in
written form ("MX5579"), with the spoken form kept in ``note``.

A fact that fails is marked ``unsupported`` and its value is cleared: it reaches the
reviewer empty, never guessed. The failure reason stays in ``note``.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import re
from dataclasses import dataclass
from typing import Any

from mdrkit.case import ComplaintCase, Evidence, Grounded, fact_specs, get_fact, set_fact
from mdrkit.transcript import Transcript, Utterance, normalize_tokens

DEFAULT_TOLERANCE_MS = 300

_NUMBER_WORDS = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
_PHONETIC = {
    "alpha": "A",
    "alfa": "A",
    "bravo": "B",
    "charlie": "C",
    "delta": "D",
    "echo": "E",
    "foxtrot": "F",
    "golf": "G",
    "hotel": "H",
    "india": "I",
    "juliet": "J",
    "juliett": "J",
    "kilo": "K",
    "lima": "L",
    "mike": "M",
    "november": "N",
    "oscar": "O",
    "papa": "P",
    "quebec": "Q",
    "romeo": "R",
    "sierra": "S",
    "tango": "T",
    "uniform": "U",
    "victor": "V",
    "whiskey": "W",
    "xray": "X",
    "x-ray": "X",
    "yankee": "Y",
    "zulu": "Z",
}
_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}


def spoken_identifier(text: str) -> str:
    """Upper-case alphanumerics with spoken digits and phonetic letters collapsed.

    "lot four seven two alpha" -> "LOT472A"; "SN-88 21" -> "SN8821".
    """
    out = []
    for tok in re.findall(r"[A-Za-z]+(?:-ray)?|\d+", text):
        low = tok.lower()
        if low in _NUMBER_WORDS:
            out.append(_NUMBER_WORDS[low])
        elif low in _PHONETIC:
            out.append(_PHONETIC[low])
        elif low in {"dash", "hyphen", "slash", "space", "dot", "point"}:
            continue
        else:
            out.append(tok.upper())
    return "".join(out)


def date_mentions(text: str, ref_year: int) -> set[dt.date]:
    """Dates a quote can support: ISO dates, numeric US dates and month-name dates."""
    found: set[dt.date] = set()
    low = text.lower()
    for y, m, d in re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", low):
        _add(found, int(y), int(m), int(d))
    for m, d, y in re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", low):
        _add(found, int(y) + (2000 if len(y) == 2 else 0), int(m), int(d))
    for name, num in _MONTHS.items():
        for d, y in re.findall(rf"\b{name}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?", low):
            _add(found, int(y) if y else ref_year, num, int(d))
        for d, y in re.findall(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{name}(?:,?\s+(\d{{4}}))?", low
        ):
            _add(found, int(y) if y else ref_year, num, int(d))
    return found


def _add(found: set[dt.date], y: int, m: int, d: int) -> None:
    # Text such as "February 30" is not a date mention, so an impossible date is skipped.
    with contextlib.suppress(ValueError):
        found.add(dt.date(y, m, d))


def _find_run(haystack: list[str], needle: list[str]) -> int | None:
    n = len(needle)
    for i in range(len(haystack) - n + 1):
        if haystack[i : i + n] == needle:
            return i
    return None


@dataclass(frozen=True)
class EvidenceCheck:
    ok: bool
    reason: str = ""


def check_evidence(ev: Evidence, utt: Utterance | None, tolerance_ms: int) -> EvidenceCheck:
    if utt is None:
        return EvidenceCheck(False, f"utterance {ev.utterance_id} does not exist")
    if utt.speaker != "caller":
        return EvidenceCheck(False, f"utterance {ev.utterance_id} was spoken by the agent")
    quote = normalize_tokens(ev.quote)
    if not quote:
        return EvidenceCheck(False, "empty quote")
    word_tokens: list[str] = []
    owners: list[int] = []
    for idx, w in enumerate(utt.words):
        for tok in normalize_tokens(w.text):
            word_tokens.append(tok)
            owners.append(idx)
    start = _find_run(word_tokens, quote)
    if start is None:
        return EvidenceCheck(False, f"quote not found verbatim in {ev.utterance_id}")
    first = utt.words[owners[start]]
    last = utt.words[owners[start + len(quote) - 1]]
    if abs(ev.start_ms - first.start_ms) > tolerance_ms:
        return EvidenceCheck(False, f"start {ev.start_ms} ms vs word timing {first.start_ms} ms")
    if abs(ev.end_ms - last.end_ms) > tolerance_ms:
        return EvidenceCheck(False, f"end {ev.end_ms} ms vs word timing {last.end_ms} ms")
    return EvidenceCheck(True)


_YES = {"yes", "yeah", "yep"}
_NO = {"no", "nope"}
_DOES_NOT_KNOW = re.compile(
    r"\b(?:(?:do|did|does)\s+not|don'?t|didn'?t|doesn'?t|dont)\s+(?:really\s+)?"
    r"(?:know|remember|recall)\b"
    r"|\b(?:can'?t|cannot|can\s+not)\s+(?:remember|recall|say|tell)\b"
    r"|\bnot\s+(?:sure|certain)\b|\bunsure\b|\bno\s+idea\b"
)


def does_not_know(quote: str) -> bool:
    """True when the quoted reply says the caller does not know or cannot recall."""
    return bool(_DOES_NOT_KNOW.search(quote.lower().replace("\u2019", "'")))


def _spoken_form(value: str) -> bool:
    """An identifier written as words: several tokens, at least one a digit or letter word."""
    toks = re.findall(r"[A-Za-z]+|\d+", value)
    words = {w for w in {*_NUMBER_WORDS, *_PHONETIC} if len(w) > 1}
    return len(toks) > 1 and any(t.lower() in words for t in toks)


def _value_supported(value: Any, kind: str, identifier: bool, quotes: str, ref_year: int) -> bool:
    if kind == "boolean":
        # A quote that opens with an explicit yes or no must agree with the value.
        toks = normalize_tokens(quotes)
        first = toks[0] if toks else ""
        return not ((value is True and first in _NO) or (value is False and first in _YES))
    if kind == "date":
        target = value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))
        return target in date_mentions(quotes, ref_year)
    if identifier and kind == "text":
        want = spoken_identifier(str(value))
        return bool(want) and want in spoken_identifier(quotes)
    return True


def verify_fact(
    g: Grounded[Any],
    path: str,
    transcript: Transcript,
    ref_year: int,
    tolerance_ms: int = DEFAULT_TOLERANCE_MS,
) -> Grounded[Any]:
    """Return the fact as ``grounded``, or as ``unsupported`` with its value cleared."""
    if g.source == "human" or g.status in {"confirmed", "edited"}:
        return g
    if g.value is None:
        return g.model_copy(update={"status": "unsupported"})
    spec = fact_specs()[path]

    def fail(reason: str) -> Grounded[Any]:
        return g.model_copy(
            update={"status": "unsupported", "value": None, "note": f"rejected AI value: {reason}"}
        )

    if not g.evidence:
        return fail("no evidence")
    utts = transcript.by_id()
    for ev in g.evidence:
        res = check_evidence(ev, utts.get(ev.utterance_id), tolerance_ms)
        if not res.ok:
            return fail(res.reason)
    quotes = " ".join(ev.quote for ev in g.evidence)
    if spec.value_type == "boolean" and does_not_know(quotes):
        return fail("the quoted reply does not know the answer")
    if not _value_supported(g.value, spec.value_type, spec.identifier, quotes, ref_year):
        return fail("value cannot be read from the quoted words")
    if spec.identifier and spec.value_type == "text" and _spoken_form(str(g.value)):
        return g.model_copy(
            update={
                "status": "grounded",
                "value": spoken_identifier(str(g.value)),
                "note": f"written form of the spoken identifier '{g.value}'",
            }
        )
    return g.model_copy(update={"status": "grounded", "note": ""})


def verify_case(
    case: ComplaintCase, transcript: Transcript, tolerance_ms: int = DEFAULT_TOLERANCE_MS
) -> ComplaintCase:
    ref_year = case.aware_at.year
    for path in fact_specs():
        g = get_fact(case, path)
        case = set_fact(case, path, verify_fact(g, path, transcript, ref_year, tolerance_ms))
    return case


@dataclass(frozen=True)
class GroundingReport:
    proposed: int
    grounded: int
    unsupported: int

    @property
    def unsupported_rate(self) -> float:
        return self.unsupported / self.proposed if self.proposed else 0.0


def report(before: ComplaintCase, after: ComplaintCase) -> GroundingReport:
    proposed = grounded = unsupported = 0
    for path in fact_specs():
        if get_fact(before, path).value is None or get_fact(before, path).source == "human":
            continue
        proposed += 1
        if get_fact(after, path).status == "grounded":
            grounded += 1
        else:
            unsupported += 1
    return GroundingReport(proposed, grounded, unsupported)
