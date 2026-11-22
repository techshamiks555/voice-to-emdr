"""claims-check: every number on a published surface must cite a ledger row.

Published surfaces are the root README, each module's README, ``docs/page.md`` and
``project.json`` claim, the core package READMEs and everything under ``site-export/``.
Code blocks, inline code, link targets and HTML comments are skipped.

A line that cites ledger IDs passes only when every cited ID exists and every number on
the line matches a value, interval bound, count or percentage of one of the cited rows,
at the precision displayed. A line with a number and no ledger ID fails. Regulation and
standard identifiers, dates, versions, arXiv IDs, hashes and numbers inside identifiers
(``qwen3:8b``, ``Form 3500A``, ``recall@5``) are not counted as numbers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from loopkit.ledger import LEDGER_ID, LEDGER_PATH, PREFIX_BY_MODULE, LedgerRow, read_ledger

_ALLOW = [
    r"\b\d{1,2} CFR (Part )?\d+(\.\d+)?(\([a-z0-9]+\))*",
    r"\u00a7+\s*\d+(\.\d+)?(\([a-z0-9]+\))*",
    r"\b(803|820|11|807|806)\.\d+(\([a-z0-9]+\))*",
    r"\bParts? \d+(,? (and )?\d+)*",
    r"\b(ISO/IEC|ISO|IEC|IMDRF/AE WG/N)\s?\d+(-\d+)?(:\d{4})?",
    r"\b(42001|42005|13485|14971|62304|803|820)\b",
    r"\bAnnex(es)? [A-H](-[A-H])?\b",
    r"\b[A-H]\.\d+(\.\d+)*\b",
    r"\b(clauses?|sections?|items?|paragraphs?) \d+(\.\d+)*(\s?(-|to|and)\s?\d+(\.\d+)*)?",
    r"\b\d+-(day|work[- ]day|calendar[- ]day)s?\b",
    r"\b(19|20)\d{2}-\d{2}(-\d{2})?(T[\d:.]+Z?)?\b",
    r"\b(19|20)\d{2}\b",
    r"\bv?\d+\.\d+\.\d+([-.+][0-9A-Za-z.]+)?\b",
    r"\b(Python|python|uv|CPython|Pydantic|Ollama|PostgreSQL|Postgres|psycopg|OWL|SPARQL|RDF|"
    r"JSON-LD|Llama|Qwen|CC BY|CC BY-SA|Apache|AGPL|LGPL|GPL|BSD|SDK|Part)[ -]\d+(\.\d+)*\b",
    r"\b\d{4}\.\d{4,5}(v\d+)?\b",
    r"\b[0-9a-f]{7,64}\b",
    r"^\s*\d+\.\s",
    r"\b(OS|FE|AH|ES|VI|RG|VE|GV)-L\d{3,}\b",
]
_ALLOW_RX = [re.compile(p, re.M) for p in _ALLOW]
_NUMBER = re.compile(
    r"(?<![\w@^/:#.\-])(\d+(?:,\d{3})*(?:\.\d+)?)(\s?%|\s?ms\b|\s?s\b|x\b)?(?![\w@^/:#\-]|\.\d)"
)
_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE = re.compile(r"`[^`]*`")
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_HTML_COMMENT = re.compile(r"<!--.*?-->")
_URL = re.compile(r"https?://\S+")


@dataclass(frozen=True)
class Problem:
    path: str
    line_no: int
    reason: str
    text: str

    def render(self) -> str:
        return f"{self.path}:{self.line_no}: {self.reason}: {self.text.strip()[:140]}"


def load_ledgers(root: Path) -> dict[str, LedgerRow]:
    rows: dict[str, LedgerRow] = {}
    for folder in PREFIX_BY_MODULE:
        for r in read_ledger(root / folder / LEDGER_PATH):
            rows[r.id] = r
    gov = root / "enterprise-sandbox" / "governance" / LEDGER_PATH
    for r in read_ledger(gov):
        rows[r.id] = r
    return rows


def published_files(root: Path) -> list[Path]:
    files = [root / "README.md"]
    for folder in PREFIX_BY_MODULE:
        files += [root / folder / "README.md", root / folder / "docs" / "page.md"]
    files += sorted((root / "packages").glob("*/README.md"))
    site = root / "site-export"
    if site.exists():
        files += sorted(p for p in site.rglob("*") if p.suffix in {".md", ".json"})
    return [f for f in files if f.exists()]


def _scrub(line: str) -> str:
    for rx in (_HTML_COMMENT, _INLINE, _LINK_TARGET, _URL):
        line = rx.sub(" ", line)
    for rx in _ALLOW_RX:
        line = rx.sub(lambda m: " " * len(m.group(0)), line)
    return line


def numbers_in(line: str) -> list[str]:
    return [m.group(1) for m in _NUMBER.finditer(_scrub(line))]


def _candidates(rows: Iterable[LedgerRow]) -> list[float]:
    out: list[float] = []
    for r in rows:
        for v in (r.value, r.ci_low, r.ci_high):
            if v is not None:
                out += [v, v * 100, v * r.n]
        out.append(float(r.n))
    return out


def _matches(display: str, candidates: list[float]) -> bool:
    text = display.replace(",", "")
    decimals = len(text.split(".")[1]) if "." in text else 0
    d = float(text)
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    return any(abs(c - d) <= tol for c in candidates)


def _text_lines(path: Path) -> Iterator[tuple[int, str]]:
    if path.suffix == ".json":
        data = json.loads(path.read_text())
        items = data if isinstance(data, list) else [data]
        for i, item in enumerate(items, 1):
            for key in ("claim", "summary", "headline"):
                if isinstance(item, dict) and isinstance(item.get(key), str):
                    yield i, item[key]
        return
    in_fence = False
    for no, line in enumerate(path.read_text().splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield no, line


def check_lines(
    path: str, lines: Iterable[tuple[int, str]], ledger: dict[str, LedgerRow]
) -> list[Problem]:
    problems = []
    for no, line in lines:
        ids = [m.group(0) for m in LEDGER_ID.finditer(line)]
        missing = [i for i in ids if i not in ledger]
        for i in missing:
            problems.append(Problem(path, no, f"ledger id {i} not found", line))
        nums = numbers_in(line)
        if not nums:
            continue
        if not ids:
            problems.append(
                Problem(path, no, f"number(s) {', '.join(nums)} without a ledger id", line)
            )
            continue
        cands = _candidates(ledger[i] for i in ids if i in ledger)
        for n in nums:
            if not _matches(n, cands):
                problems.append(Problem(path, no, f"number {n} does not match cited rows", line))
    return problems


def check_project_json(path: Path, ledger: dict[str, LedgerRow], root: Path) -> list[Problem]:
    data = json.loads(path.read_text())
    rel = str(path.relative_to(root))
    problems = check_lines(rel, [(1, data.get("claim", ""))], ledger)
    listed = set(data.get("ledger_ids", []))
    cited = {m.group(0) for m in LEDGER_ID.finditer(data.get("claim", ""))}
    for i in sorted(cited - listed):
        problems.append(Problem(rel, 1, f"claim cites {i} but ledger_ids does not list it", ""))
    for i in sorted(listed - set(ledger)):
        problems.append(Problem(rel, 1, f"ledger_ids lists unknown id {i}", ""))
    return problems


def check_repository(root: Path, extra: Iterable[Path] = ()) -> list[Problem]:
    ledger = load_ledgers(root)
    problems: list[Problem] = []
    for f in [*published_files(root), *extra]:
        rel = str(f.relative_to(root)) if f.is_relative_to(root) else str(f)
        problems += check_lines(rel, _text_lines(f), ledger)
    for folder in PREFIX_BY_MODULE:
        pj = root / folder / "project.json"
        if pj.exists():
            problems += check_project_json(pj, ledger, root)
    return problems
