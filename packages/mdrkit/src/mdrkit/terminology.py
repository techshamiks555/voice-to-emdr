"""Reader for the pinned FDA CDRH terminology subset file (NCI EVS, version 26.08e).

Shared by modules that need code labels at run time (coding evals, prompts). Labels are
read from the local download and are not redistributed; only codes are committed.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

URL = (
    "https://evs.nci.nih.gov/ftp1/FDA/CDRH/Archive/CDRH_2026/"
    "FDA-CDRH_NCIt_Terminology_Subsets_2026-08-31.txt"
)
SHA256 = "59359a90a6cbec9e293409fc1aff689a05e1516340b79b4d9200f915978bd111"
FILENAME = "FDA-CDRH_NCIt_Terminology_Subsets.txt"


@dataclass(frozen=True)
class Term:
    code: str
    subset: str
    label: str
    alt_label: str
    definition: str
    fda_code: str
    ncit_code: str

    @property
    def annex(self) -> str:
        return self.code[0]


def parent_of(code: str, known: set[str]) -> str | None:
    """Nearest existing ancestor: the longest proper prefix of the code that is a code."""
    for end in range(len(code) - 1, 2, -1):
        if code[:end] in known:
            return code[:end]
    return None


def load_terms(path: Path, *, verify: bool = True) -> dict[str, Term]:
    raw = Path(path).read_bytes()
    if verify and hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("terminology file does not match the pinned checksum")
    reader = csv.reader(io.StringIO(raw.decode("utf-8")), delimiter="\t")
    next(reader)
    terms = {}
    for r in reader:
        if len(r) < 9 or not r[8].strip():
            continue
        code = r[8].strip().removeprefix("IMDRF:")
        alt = r[3].strip() if r[3].strip().lower() != r[5].strip().lower() else ""
        terms[code] = Term(
            code=code,
            subset=r[1].strip(),
            label=r[5].strip(),
            alt_label=alt,
            definition=r[7].strip() or r[4].strip(),
            fda_code=r[6].strip(),
            ncit_code=r[2].strip(),
        )
    return terms


def ancestors(code: str, known: set[str]) -> list[str]:
    out = []
    cur = parent_of(code, known)
    while cur is not None:
        out.append(cur)
        cur = parent_of(cur, known)
    return out


def find_file(*roots: Path) -> Path:
    for root in roots:
        for cand in (root / "data" / "raw" / FILENAME, root / FILENAME):
            if cand.exists():
                return cand
    raise FileNotFoundError(f"{FILENAME} not found; run `make data` (or `onto fetch`)")
