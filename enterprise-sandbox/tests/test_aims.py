"""aims check on a small throwaway repository with its own git history."""

import os
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from enterprise_sandbox.governance.aims import check, write_reports

IDS = ["4", "5", "7", "9", "10"] + [f"A.{i}" for i in range(2, 11)]


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        },
    )


def build(root: Path, evidence=None, risk_controls=("A.2",), policy_marker=True):
    gov = root / "enterprise-sandbox" / "governance"
    gov.mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs" / "note.md").write_text(
        "See [the policy](../enterprise-sandbox/governance/policy.md).\n"
    )
    (root / "src").mkdir()
    (root / "src" / "code.py").write_text("x = 1\n")
    (root / "tests").mkdir()
    (root / "tests" / "test_x.py").write_text("def test_x(): pass\n")
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("jobs:\n  test:\n    runs-on: x\n")
    marker = "Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed."
    (gov / "policy.md").write_text(f"# Policy\n\n{marker if policy_marker else 'Final.'}\n")
    entries = [
        {
            "id": i,
            "kind": "annex_a" if i.startswith("A") else "clause",
            "label": f"label {i}",
            "applicable": True,
            "reason": "r",
            "status": "implemented",
            "evidence": evidence
            or [{"file": "docs/note.md"}, {"test": "tests/test_x.py"}, {"ci_job": "test"}],
        }
        for i in IDS
    ]
    (gov / "control-map.yaml").write_text(
        yaml.safe_dump(
            {"note": "identifiers only, not checked against the standard text", "entries": entries}
        )
    )
    (gov / "risk-register.yaml").write_text(
        yaml.safe_dump(
            {
                "risks": [
                    {
                        "id": "R-01",
                        "title": "t",
                        "owner": "o",
                        "severity": 3,
                        "likelihood": 1,
                        "treatment": "t",
                        "controls": list(risk_controls),
                        "checks": [{"test": "tests/test_x.py"}],
                        "status": "open",
                    }
                ]
            }
        )
    )
    (gov / "approvals.yaml").write_text(yaml.safe_dump({"documents": {"policy.md": "draft"}}))
    (gov / "incident-log.yaml").write_text("incidents: []\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return gov


def test_complete_evidence_passes_and_reports_are_written(tmp_path: Path):
    gov = build(tmp_path)
    res = check(tmp_path)
    assert res.ok, res.errors
    write_reports(tmp_path, res)
    soa = (gov / "soa.md").read_text()
    assert "self-assessed" in soa and "| A.6 | label A.6 | yes |" in soa
    assert "tests/test_x.py" in (gov / "evidence-index.md").read_text()


def test_missing_evidence_fails(tmp_path: Path):
    build(
        tmp_path,
        evidence=[
            {"file": "docs/gone.md"},
            {"ledger": "OS-L001"},
            {"ci_job": "nope"},
            {"manual": "short"},
        ],
    )
    errors = check(tmp_path).errors
    assert any("docs/gone.md does not exist" in e for e in errors)
    assert any("ledger id OS-L001 not found" in e for e in errors)
    assert any("CI job nope" in e for e in errors)
    assert any("manual check" in e for e in errors)


def test_stale_evidence_fails(tmp_path: Path):
    build(tmp_path, evidence=[{"file": "docs/note.md", "covers": ["src/code.py"]}])
    assert check(tmp_path).ok
    time.sleep(1.1)
    (tmp_path / "src" / "code.py").write_text("x = 2\n")
    git(tmp_path, "commit", "-qam", "change code without updating its evidence")
    errors = check(tmp_path).errors
    assert any("older than the last change to src/code.py" in e for e in errors)


def test_broken_link_unknown_control_and_lost_draft_marker(tmp_path: Path):
    build(tmp_path, risk_controls=("A.99",), policy_marker=False)
    (tmp_path / "docs" / "note.md").write_text("See [missing](nowhere.md).\n")
    errors = check(tmp_path).errors
    assert any("link to nowhere.md does not resolve" in e for e in errors)
    assert any("control A.99 is not in the control map" in e for e in errors)
    assert any("draft marker is missing" in e for e in errors)


def test_closed_incident_needs_action_and_real_commit(tmp_path: Path):
    gov = build(tmp_path)
    (gov / "incident-log.yaml").write_text(
        yaml.safe_dump(
            {
                "incidents": [
                    {
                        "id": "I-1",
                        "status": "closed",
                        "corrective_action": "",
                        "closing_commit": "deadbeef",
                    }
                ]
            }
        )
    )
    errors = check(tmp_path).errors
    assert any("closed without a corrective action" in e for e in errors)
    assert any("closing commit deadbeef not found" in e for e in errors)


@pytest.mark.parametrize("missing_id", ["A.6", "9"])
def test_every_objective_and_clause_must_be_mapped(tmp_path: Path, missing_id):
    gov = build(tmp_path)
    data = yaml.safe_load((gov / "control-map.yaml").read_text())
    data["entries"] = [e for e in data["entries"] if e["id"] != missing_id]
    (gov / "control-map.yaml").write_text(yaml.safe_dump(data))
    assert any(f"no entry for {missing_id}" in e for e in check(tmp_path).errors)
