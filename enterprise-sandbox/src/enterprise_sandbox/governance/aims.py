"""aims check: governance evidence must exist, be fresh, and link up.

Reads the control map, risk register, approvals and incident log in
``enterprise-sandbox/governance/`` and fails when:

- an applicable control-map entry has no evidence, or points to evidence that does not
  exist (a file, a test, a ledger id or a CI job), or a manual check without instructions;
- a file evidence item is older than the last change to the paths it covers;
- a relative link inside a markdown evidence file does not resolve;
- a risk names a control that is not in the map, or a check that does not exist;
- a governance document listed as draft has lost its draft marker, or one listed as
  approved has no approval record;
- an incident marked closed has no corrective action or names a commit that does not exist.

It writes a draft Statement of Applicability (``soa.md``) and an evidence index
(``evidence-index.md``). The governance work is aligned with ISO/IEC 42001,
self-assessed; the map uses identifiers only and is not checked against the standard text.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from loopkit.claims import load_ledgers

GOV = Path("enterprise-sandbox") / "governance"
DRAFT_MARKER = "draft, awaiting owner approval"
EVIDENCE_KINDS = ("file", "test", "ledger", "ci_job", "manual")
RISK_CHECK_KINDS = ("file", "test", "ledger", "ci_job", "planned", "untested")
_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


@dataclass
class Result:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    evidence: list[dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _git(root: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""
    return out.stdout.strip()


def last_change(root: Path, rel: str) -> float:
    """Time of the last change to a path: the working copy if dirty, else its last commit."""
    path = root / rel
    if _git(root, "status", "--porcelain", "--", rel):
        if path.is_dir():
            return max((p.stat().st_mtime for p in path.rglob("*") if p.is_file()), default=0.0)
        return path.stat().st_mtime if path.exists() else 0.0
    stamp = _git(root, "log", "-1", "--format=%ct", "--", rel)
    if stamp:
        return float(stamp)
    return path.stat().st_mtime if path.exists() else 0.0


def ci_jobs(root: Path) -> set[str]:
    jobs: set[str] = set()
    for wf in (root / ".github" / "workflows").glob("*.yml"):
        data = yaml.safe_load(wf.read_text()) or {}
        jobs |= set((data.get("jobs") or {}).keys())
    return jobs


def _check_links(root: Path, rel: str, res: Result) -> None:
    path = root / rel
    if path.suffix != ".md" or not path.exists():
        return
    for target in _LINK.findall(path.read_text()):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        if not (path.parent / target).exists():
            res.errors.append(f"{rel}: link to {target} does not resolve")


def check_evidence(
    root: Path, where: str, item: dict[str, Any], ledger: set[str], jobs: set[str], res: Result
) -> None:
    kinds = [k for k in EVIDENCE_KINDS if k in item]
    if len(kinds) != 1:
        res.errors.append(f"{where}: evidence item needs exactly one of {EVIDENCE_KINDS}")
        return
    kind = kinds[0]
    ref = str(item[kind])
    res.evidence.append({"where": where, "kind": kind, "ref": ref})
    if kind in ("file", "test"):
        if not (root / ref).exists():
            res.errors.append(f"{where}: {kind} evidence {ref} does not exist")
            return
        if kind == "test" and not re.search(r"(^|/)tests/test_[\w]+\.py$", ref):
            res.errors.append(f"{where}: {ref} is not a test file")
        for covered in item.get("covers", []) or []:
            if not (root / covered).exists():
                res.errors.append(f"{where}: covered path {covered} does not exist")
            elif last_change(root, ref) < last_change(root, covered):
                res.errors.append(f"{where}: {ref} is older than the last change to {covered}")
        _check_links(root, ref, res)
    elif kind == "ledger" and ref not in ledger:
        res.errors.append(f"{where}: ledger id {ref} not found")
    elif kind == "ci_job" and ref not in jobs:
        res.errors.append(f"{where}: CI job {ref} not found in .github/workflows")
    elif kind == "manual" and len(ref.strip()) < 20:
        res.errors.append(f"{where}: a manual check must say how a person checks it")


def check(root: Path, gov: Path | None = None) -> Result:
    gov = gov or root / GOV
    res = Result()
    ledger = set(load_ledgers(root))
    jobs = ci_jobs(root)
    cmap = yaml.safe_load((gov / "control-map.yaml").read_text())
    if "not checked against the standard text" not in str(cmap.get("note", "")):
        res.errors.append("control-map.yaml: must say it is not checked against the standard text")
    ids = set()
    for e in cmap["entries"]:
        eid = str(e["id"])
        ids.add(eid)
        for key in ("kind", "label", "applicable", "reason", "status"):
            if key not in e:
                res.errors.append(f"control {eid}: missing {key}")
        if e.get("status") not in ("implemented", "partial", "planned"):
            res.errors.append(f"control {eid}: status must be implemented, partial or planned")
        evidence = e.get("evidence") or []
        if e.get("applicable") and not evidence:
            res.errors.append(f"control {eid}: applicable but has no evidence")
        for item in evidence:
            check_evidence(root, f"control {eid}", item, ledger, jobs, res)
    wanted = {f"A.{i}" for i in range(2, 11)} | {str(i) for i in (4, 5, 7, 9, 10)}
    for missing in sorted(wanted - ids):
        res.errors.append(f"control map has no entry for {missing}")

    register = yaml.safe_load((gov / "risk-register.yaml").read_text())
    for r in register["risks"]:
        rid = r.get("id", "?")
        for key in (
            "title",
            "owner",
            "severity",
            "likelihood",
            "treatment",
            "controls",
            "checks",
            "status",
        ):
            if key not in r:
                res.errors.append(f"risk {rid}: missing {key}")
        for c in r.get("controls", []):
            if str(c) not in ids:
                res.errors.append(f"risk {rid}: control {c} is not in the control map")
        for item in r.get("checks", []):
            kinds = [k for k in RISK_CHECK_KINDS if k in item]
            if len(kinds) != 1:
                res.errors.append(f"risk {rid}: check needs exactly one of {RISK_CHECK_KINDS}")
            elif kinds[0] in ("planned", "untested"):
                res.warnings.append(f"risk {rid}: {kinds[0]}: {item[kinds[0]]}")
            else:
                check_evidence(root, f"risk {rid}", item, ledger, jobs, res)

    approvals = yaml.safe_load((gov / "approvals.yaml").read_text())["documents"]
    for doc, status in approvals.items():
        path = gov / doc
        if not path.exists():
            res.errors.append(f"approvals.yaml lists {doc}, which does not exist")
            continue
        text = path.read_text()
        if status == "draft" and DRAFT_MARKER not in text:
            res.errors.append(f"{doc}: listed as draft but the draft marker is missing")
        elif isinstance(status, dict) and status.get("status") == "approved":
            if not status.get("date") or not status.get("record"):
                res.errors.append(f"{doc}: approval needs a date and a record of how it was given")
        elif status not in ("draft",) and not isinstance(status, dict):
            res.errors.append(f"{doc}: unknown approval status {status!r}")
        if "ISO/IEC 42001" in text and "self-assessed" not in text:
            res.errors.append(f"{doc}: mentions ISO/IEC 42001 without 'self-assessed'")

    incidents = (yaml.safe_load((gov / "incident-log.yaml").read_text()) or {}).get("incidents")
    for inc in incidents or []:
        iid = inc.get("id", "?")
        if inc.get("status") == "closed":
            if not inc.get("corrective_action"):
                res.errors.append(f"incident {iid}: closed without a corrective action")
            commit = str(inc.get("closing_commit", ""))
            if not commit or not _git(root, "cat-file", "-t", commit):
                res.errors.append(f"incident {iid}: closing commit {commit or '(none)'} not found")
    return res


def write_reports(root: Path, res: Result, gov: Path | None = None) -> None:
    gov = gov or root / GOV
    cmap_text = (gov / "control-map.yaml").read_text()
    cmap = yaml.safe_load(cmap_text)
    digest = hashlib.sha256(cmap_text.encode()).hexdigest()[:16]
    lines = [
        "# Statement of Applicability (draft)",
        "",
        "Generated by `make aims-check` from `control-map.yaml` "
        f"(sha256 {digest}). Aligned with ISO/IEC 42001, self-assessed; identifiers only, "
        "not checked against the standard text. Draft, awaiting owner approval.",
        "",
        "| Id | My label | Applicable | Justification | Status | Evidence |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for e in cmap["entries"]:
        ev = "; ".join(
            f"{k}: {v}"
            for item in e.get("evidence", [])
            for k, v in item.items()
            if k in EVIDENCE_KINDS
        )
        lines.append(
            f"| {e['id']} | {e['label']} | {'yes' if e['applicable'] else 'no'} | "
            f"{e['reason']} | {e['status']} | {ev} |"
        )
    (gov / "soa.md").write_text("\n".join(lines) + "\n")
    idx = [
        "# Evidence index",
        "",
        "Generated by `make aims-check`. Every item below was "
        "checked to exist (and, where it covers code, to be at least as new as that code).",
        "",
        "| Referenced by | Kind | Evidence |",
        "| --- | --- | --- |",
    ]
    seen = set()
    for item in res.evidence:
        key = (item["where"], item["kind"], item["ref"])
        if key not in seen:
            seen.add(key)
            idx.append(f"| {item['where']} | {item['kind']} | {item['ref']} |")
    (gov / "evidence-index.md").write_text("\n".join(idx) + "\n")
