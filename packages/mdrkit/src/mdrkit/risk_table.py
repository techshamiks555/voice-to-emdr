"""Versioned device-risk table: is a malfunction likely to cause serious harm if it recurs?

21 CFR 803.50(a)(2) makes a malfunction reportable when the device "would be likely to
cause or contribute to a death or serious injury if the malfunction were to recur". That
judgment comes from this table, never from the LLM. Defaults are derived from the FDA
product classification file (foiclass) flags; curated overrides carry a written
rationale. Every label is rule-derived and the table version is stamped on each triage.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal

import yaml

Risk = Literal["likely", "not_likely", "unknown"]
TABLE_FILE = "device_risk_table.yaml"


@dataclass(frozen=True)
class RiskEntry:
    product_code: str
    device_name: str
    device_class: str
    implant: bool
    life_sustain_support: bool
    malfunction_risk: Risk
    basis: str
    rationale: str


@dataclass(frozen=True)
class DeviceRiskTable:
    version: str
    source: str
    entries: dict[str, RiskEntry]

    def lookup(self, product_code: str | None) -> RiskEntry | None:
        if product_code is None:
            return None
        return self.entries.get(product_code.strip().upper())

    def risk(self, product_code: str | None) -> Risk:
        entry = self.lookup(product_code)
        return entry.malfunction_risk if entry else "unknown"


def derive_risk(implant: bool, life_sustain: bool) -> tuple[Risk, str, str]:
    """Default label from foiclass flags, before curated overrides."""
    if life_sustain:
        return (
            "likely",
            "RT1",
            "foiclass life-sustain/support flag is Y; guidance 2.14 treats malfunctions of "
            "life-supporting or life-sustaining devices as reportable",
        )
    if implant:
        return (
            "unknown",
            "RT2",
            "foiclass implant flag is Y; guidance 2.14 says an implant malfunction is not "
            "reportable on that basis alone, so a human decides",
        )
    return ("unknown", "RT3", "no flag settles the question; a human decides")


def build_table(
    foiclass_rows: list[dict[str, str]],
    overrides: dict[str, dict[str, str]],
    codes: list[str],
    source: str,
) -> dict[str, object]:
    by_code = {r["PRODUCTCODE"]: r for r in foiclass_rows}
    entries = {}
    for code in sorted(set(codes)):
        if code not in by_code:
            raise KeyError(f"product code {code} is not in foiclass")
        r = by_code[code]
        implant = r.get("Implant_Flag", "").strip().upper() == "Y"
        life = r.get("Life_Sustain_support_flag", "").strip().upper() == "Y"
        risk, basis, why = derive_risk(implant, life)
        if code in overrides:
            risk = overrides[code]["malfunction_risk"]  # type: ignore[assignment]
            basis, why = "curated", overrides[code]["rationale"]
        entries[code] = {
            "device_name": r["DEVICENAME"].strip(),
            "device_class": r["DEVICECLASS"].strip(),
            "implant": implant,
            "life_sustain_support": life,
            "malfunction_risk": risk,
            "basis": basis,
            "rationale": why,
        }
    body = json.dumps(entries, sort_keys=True).encode()
    return {
        "version": "sha256:" + hashlib.sha256(body).hexdigest()[:16],
        "source": source,
        "entries": entries,
    }


def load_table(path: Path | None = None) -> DeviceRiskTable:
    if path is None:
        text = resources.files("mdrkit.data").joinpath(TABLE_FILE).read_text()
    else:
        text = Path(path).read_text()
    data = yaml.safe_load(text)
    entries = {
        code: RiskEntry(product_code=code, **fields) for code, fields in data["entries"].items()
    }
    return DeviceRiskTable(
        version=str(data["version"]), source=str(data["source"]), entries=entries
    )
