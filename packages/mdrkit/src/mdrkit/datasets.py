"""`make data`: download, pin, strip and scrub the datasets into data/.

Every download is pinned by size and SHA-256 with its source URL and download date. A
later download whose checksum differs from the pin stops with an error unless
``repin=True``, so silent upstream changes cannot slip into results. GMDN fields are
removed from every FDA record before storage and complaint narratives are scrubbed of
personal data before anything else reads them. Data cards are written next to the pins.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import io
import json
import urllib.request
import zipfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from mdrkit.pii import residual_hits, scrub

USER_AGENT = "voice-to-emdr-data/0.1 (demonstration build)"
NARRATIVE_FIELDS = ("text",)


@dataclass(frozen=True)
class Source:
    name: str
    title: str
    url: str
    filename: str
    licence: str
    licence_url: str
    page_url: str
    process: str
    split: str | None = None


def load_sources() -> list[Source]:
    data = yaml.safe_load(resources.files("mdrkit.data").joinpath("sources.yaml").read_text())
    return [Source(**s) for s in data["sources"]]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def strip_gmdn(obj: Any, counter: Counter[str] | None = None) -> Any:
    """Remove every key whose name mentions GMDN, at any depth."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if "gmdn" in k.lower():
                if counter is not None:
                    counter["gmdn_fields_removed"] += 1
                continue
            out[k] = strip_gmdn(v, counter)
        return out
    if isinstance(obj, list):
        return [strip_gmdn(v, counter) for v in obj]
    return obj


def download(source: Source, raw_dir: Path, pins: dict[str, Any], repin: bool) -> dict[str, Any]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    target = raw_dir / source.filename
    if not target.exists():
        req = urllib.request.Request(source.url, headers={"User-Agent": USER_AGENT})
        tmp = target.with_suffix(target.suffix + ".part")
        with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as fh:
            while chunk := resp.read(1 << 20):
                fh.write(chunk)
        tmp.replace(target)
        downloaded = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        downloaded = pins.get(source.name, {}).get("downloaded_utc", "unknown (file present)")
    pin: dict[str, Any] = {
        "url": source.url,
        "filename": source.filename,
        "bytes": target.stat().st_size,
        "sha256": sha256_file(target),
        "downloaded_utc": downloaded,
    }
    old = pins.get(source.name)
    if old and old["sha256"] != pin["sha256"] and not repin:
        raise RuntimeError(
            f"{source.name}: checksum {pin['sha256'][:12]} differs from pin {old['sha256'][:12]}; "
            "upstream changed. Re-run with --repin to accept a new snapshot."
        )
    if old and old["sha256"] == pin["sha256"]:
        pin["downloaded_utc"] = old["downloaded_utc"]
    return pin


def iter_device_events(path: Path) -> Iterator[dict[str, Any]]:
    with zipfile.ZipFile(path) as z:
        member = z.namelist()[0]
        with z.open(member) as fh:
            data = json.load(io.TextIOWrapper(fh, encoding="utf-8"))
    yield from data["results"]


def slim_event(rec: dict[str, Any], counts: Counter[str]) -> dict[str, Any]:
    """Keep the fields later modules use; scrub every narrative."""
    rec = strip_gmdn(rec, counts)
    texts = []
    for t in rec.get("mdr_text", []) or []:
        res = scrub(t.get("text", "") or "")
        for label, n in res.replaced.items():
            counts[f"pii_{label}"] += n
        texts.append({"text_type_code": t.get("text_type_code"), "text": res.text})
    devices = [
        {
            "brand_name": d.get("brand_name"),
            "generic_name": d.get("generic_name"),
            "product_code": d.get("device_report_product_code"),
            "manufacturer": d.get("manufacturer_d_name"),
            "device_class": (d.get("openfda") or {}).get("device_class"),
            "device_name": (d.get("openfda") or {}).get("device_name"),
        }
        for d in rec.get("device", []) or []
    ]
    patients = [
        {
            "patient_problems": p.get("patient_problems"),
            "outcomes": p.get("sequence_number_outcome"),
        }
        for p in rec.get("patient", []) or []
    ]
    return {
        "report_number": rec.get("report_number"),
        "mdr_report_key": rec.get("mdr_report_key"),
        "date_received": rec.get("date_received"),
        "date_of_event": rec.get("date_of_event"),
        "event_type": rec.get("event_type"),
        "report_source_code": rec.get("report_source_code"),
        "product_problems": rec.get("product_problems") or [],
        "remedial_action": rec.get("remedial_action") or [],
        "devices": devices,
        "patients": patients,
        "mdr_text": texts,
    }


def process_device_event(source: Source, raw: Path, out_dir: Path) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{source.name}.jsonl.gz"
    residual: Counter[str] = Counter()
    n = 0
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        for rec in iter_device_events(raw):
            slim = slim_event(rec, counts)
            for t in slim["mdr_text"]:
                residual.update(residual_hits(t["text"]))
            fh.write(json.dumps(slim, sort_keys=True) + "\n")
            n += 1
    return {
        "records": n,
        "output": str(out),
        "counts": dict(counts),
        "residual_pii_hits": dict(residual),
        "split": source.split,
    }


def process_foiclass(source: Source, raw: Path, out_dir: Path) -> dict[str, Any]:
    with zipfile.ZipFile(raw) as z:
        text = z.read(z.namelist()[0]).decode("latin-1")
    lines = text.splitlines()
    header = lines[0].split("|")
    rows = [dict(zip(header, ln.split("|"), strict=False)) for ln in lines[1:] if ln.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "foiclass.jsonl.gz"
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(strip_gmdn(r), sort_keys=True) + "\n")
    return {"records": len(rows), "output": str(out), "columns": header}


def read_foiclass(data_dir: Path) -> list[dict[str, str]]:
    path = data_dir / "processed" / "foiclass.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def data_card(source: Source, pin: dict[str, Any], result: dict[str, Any]) -> str:
    lines = [
        f"# Data card: {source.title}",
        "",
        f"- Name: `{source.name}`",
        f"- Source URL: {source.url}",
        f"- Source page: {source.page_url}",
        f"- Licence and terms: {source.licence} ({source.licence_url})",
        f"- Downloaded (UTC): {pin['downloaded_utc']}",
        f"- Size: {pin['bytes']} bytes",
        f"- SHA-256: `{pin['sha256']}`",
        "- Stored: under `data/` (git-ignored); not redistributed by this repository.",
    ]
    if source.process == "device_event":
        counts = result.get("counts", {})
        pii = {k[4:]: v for k, v in counts.items() if k.startswith("pii_")}
        lines += [
            f"- Records: {result['records']}",
            f"- Split role: {source.split}",
            f"- GMDN fields removed: {counts.get('gmdn_fields_removed', 0)}",
            f"- Narrative scrub replacements: {json.dumps(pii, sort_keys=True) or '{}'}",
            f"- Residual pattern hits after scrub: {json.dumps(result['residual_pii_hits'])}",
            "- Processing: GMDN keys stripped at any depth; narratives scrubbed by "
            "`mdrkit.pii.scrub` before storage; fields reduced to those later modules use.",
            "- Limitations: one partition part as published by openFDA, not a random sample; "
            "FDA codes in reports are silver labels assigned by reporters and FDA staff; "
            "narratives are as submitted, with FDA redactions such as (b)(6).",
        ]
    elif source.process == "foiclass":
        lines += [
            f"- Records: {result['records']}",
            "- Processing: parsed from pipe-delimited text; no personal data.",
        ]
    else:
        lines += ["- Processing: none; read at build time by ontology-studio."]
    return "\n".join(lines) + "\n"


def run(
    data_dir: Path, cards_dir: Path, *, only: list[str] | None = None, repin: bool = False
) -> dict[str, Any]:
    pins_path = cards_dir / "pins.json"
    pins: dict[str, Any] = json.loads(pins_path.read_text()) if pins_path.exists() else {}
    summary = {}
    for src in load_sources():
        if only and src.name not in only:
            continue
        pin = download(src, data_dir / "raw", pins, repin)
        raw = data_dir / "raw" / src.filename
        if src.process == "device_event":
            result = process_device_event(src, raw, data_dir / "processed")
        elif src.process == "foiclass":
            result = process_foiclass(src, raw, data_dir / "processed")
        else:
            result = {}
        pins[src.name] = pin
        cards_dir.mkdir(parents=True, exist_ok=True)
        (cards_dir / f"{src.name}.md").write_text(data_card(src, pin, result))
        summary[src.name] = {"pin": pin, **{k: v for k, v in result.items() if k != "columns"}}
    pins_path.write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n")
    return summary
