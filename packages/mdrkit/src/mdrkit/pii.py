"""Personal-data scrub for complaint narratives, applied before any model sees them.

FDA removes reporter identities and personal or medical information before releasing
MAUDE data, and marks redactions such as "(b)(6)". Narratives can still carry leftover
identifiers, so this pass replaces e-mail addresses, phone numbers, SSN-like numbers,
street addresses, ZIP codes, dates of birth, honorific-plus-name patterns, medical record
numbers and ages over 89 with typed placeholders, and counts what it replaced. It is a
pattern-based scrub, not a guarantee; ``residual_hits`` audits scrubbed text.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")),
    (
        "DOB",
        re.compile(
            r"\b(?:DOB|D\.O\.B\.|date of birth|born(?: on)?)\s*[:\-]?\s*"
            r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|[A-Z][a-z]+ \d{1,2},? \d{4})",
            re.I,
        ),
    ),
    (
        "MRN",
        re.compile(
            r"\b(?:MRN|medical record (?:number|no\.?)|patient id)\s*[:#]?\s*\w*\d\w*", re.I
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,6}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|"
            r"Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl)\b\.?"
        ),
    ),
    ("ZIP", re.compile(r"\b\d{5}-\d{4}\b")),
    ("NAME", re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Nurse)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b")),
    ("AGE", re.compile(r"\b(?:9\d|1[0-1]\d)[\s-]*(?:year|yr)s?[\s-]*old\b", re.I)),
]


@dataclass(frozen=True)
class ScrubResult:
    text: str
    replaced: dict[str, int]


def scrub(text: str) -> ScrubResult:
    counts: Counter[str] = Counter()
    for label, rx in _PATTERNS:

        def repl(m: re.Match[str], label: str = label) -> str:
            counts[label] += 1
            return f"[{label}]"

        text = rx.sub(repl, text)
    return ScrubResult(text, dict(counts))


def residual_hits(text: str) -> dict[str, int]:
    """Patterns still present after scrubbing (should be empty)."""
    return {label: len(rx.findall(text)) for label, rx in _PATTERNS if rx.findall(text)}
