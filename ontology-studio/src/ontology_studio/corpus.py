"""Regulation corpus: 21 CFR Part 803 paragraphs from eCFR section pages.

The regulation text is a US government work in the public domain, so the parsed
paragraphs are committed (``corpus/ecfr-part803.jsonl``) with each page's URL, fetch time
and SHA-256. eCFR is an editorial compilation, not the official legal edition.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import urllib.request
from pathlib import Path

SECTIONS = [
    "803.3",
    "803.10",
    "803.11",
    "803.12",
    "803.17",
    "803.18",
    "803.20",
    "803.22",
    "803.50",
    "803.52",
    "803.53",
    "803.56",
]
URL = "https://www.ecfr.gov/current/title-21/section-{section}"
_P = re.compile(r'<p[^>]*data-title="(803\.[0-9]+[^"]*)"[^>]*>(.*?)</p>', re.S)
_TAG = re.compile(r"<[^>]+>")


def parse_section(page: str, section: str) -> list[dict[str, str]]:
    out = []
    for pid, body in _P.findall(page):
        if not pid.startswith(section):
            continue
        text = re.sub(r"\s+", " ", html.unescape(_TAG.sub("", body))).strip()
        if text:
            out.append({"paragraph": f"21 CFR {pid}", "section": section, "text": text})
    return out


def fetch(out: Path, sections: list[str] = SECTIONS) -> int:
    rows = []
    agent = "Mozilla/5.0 (X11; Linux x86_64) voice-to-emdr-corpus/0.1"
    for section in sections:
        url = URL.format(section=section)
        req = urllib.request.Request(url, headers={"User-Agent": agent})
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
        fetched = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for row in parse_section(raw.decode("utf-8"), section):
            rows.append(
                {
                    **row,
                    "source_url": url,
                    "fetched_utc": fetched,
                    "page_sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    return len(rows)


def load(path: Path) -> list[dict[str, str]]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
