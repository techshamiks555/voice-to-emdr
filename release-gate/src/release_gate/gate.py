"""The gate: read every module's eval manifest, compare candidate with baseline, decide.

Inputs are committed results only (raw item scores, ledger rows, manifests) at two git
revisions, so a decision replays offline from the repository. The decision blocks on a
paired regression, missing metadata, a miss in a zero-tolerance suite, an SLO breach,
a misconfigured suite or a failed governance check. A decision can be frozen into a
case folder (inputs plus verdicts) and replayed anywhere, including a split copy.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from loopkit.manifest import GateRule, ItemScores, Manifest
from release_gate.rules import Decision, evaluate
from release_gate.scores import Scores, ScoresError, load, missing_meta, read_text

MODULES = (
    "ontology-studio",
    "finetune-eval",
    "agent-harness",
    "enterprise-sandbox",
    "voice-intake",
    "release-gate",
    "product",
)
ITEM_RULES = ("paired_bootstrap", "eprocess", "zero_misses", "floor_report_only")


@dataclass
class Inputs:
    """Everything a decision depends on, as plain data that can be frozen and replayed."""

    module: str
    suite: str
    rule: dict[str, Any]
    base: dict[str, Any] | None = None
    cand: dict[str, Any] | None = None
    ledger_value: float | None = None
    missing_meta: list[str] = field(default_factory=list)
    problem: str | None = None


@dataclass
class Report:
    base: str
    head: str
    decisions: list[Decision]
    inputs: list[Inputs]

    @property
    def blocked(self) -> bool:
        return any(d.status == "block" for d in self.decisions)

    def to_json(self) -> dict[str, Any]:
        return {
            "base": self.base,
            "head": self.head,
            "blocked": self.blocked,
            "decisions": [asdict(d) for d in self.decisions],
        }

    def markdown(self) -> str:
        lines = [
            f"# Release gate: {'BLOCKED' if self.blocked else 'PASSED'}",
            "",
            f"Baseline `{self.base}`, candidate `{self.head}`.",
            "",
            "| Module | Suite | Rule | Status | Detail |",
            "| --- | --- | --- | --- | --- |",
        ]
        for d in self.decisions:
            lines.append(f"| {d.module} | {d.suite} | {d.rule} | {d.status} | {d.detail} |")
        return "\n".join(lines) + "\n"


def _scores_json(s: Scores | None) -> dict[str, Any] | None:
    return None if s is None else {"items": s.items, "meta": s.meta, "source": s.source}


def _scores(d: dict[str, Any] | None) -> Scores | None:
    return None if d is None else Scores(dict(d["items"]), dict(d.get("meta", {})), d["source"])


def ledger_value(repo: Path, module: str, ledger_id: str, rev: str | None) -> float | None:
    text = read_text(repo, f"{module}/ledger/ledger.jsonl", rev)
    for line in (text or "").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("id") == ledger_id:
                return float(row["value"])
    return None


def _manifest(repo: Path, module: str, rev: str | None) -> Manifest | None:
    text = read_text(repo, f"{module}/evals.yaml", rev)
    return None if text is None else Manifest.model_validate(yaml.safe_load(text) or {})


def _gated(manifest: Manifest | None) -> set[tuple[str, str, str]]:
    """(suite, rule kind, metric) for every rule the gate replays."""
    if manifest is None:
        return set()
    return {
        (s.name, r.kind, r.metric) for s in manifest.suites if s.replays_from_cache for r in s.gate
    }


def collect(repo: Path, base: str, head: str | None, modules: tuple[str, ...]) -> list[Inputs]:
    """Inputs for every rule in the candidate's manifests, plus a blocking input for every
    rule the baseline gated that the candidate dropped: a change cannot switch its own
    gate off by editing its manifest."""
    out: list[Inputs] = []
    for module in modules:
        manifest = _manifest(repo, module, head)
        removed = _gated(_manifest(repo, module, base)) - _gated(manifest)
        for suite_name, kind, metric in sorted(removed):
            out.append(
                Inputs(
                    module,
                    suite_name,
                    {"kind": kind, "metric": metric},
                    problem="the candidate removed or stopped replaying a rule the baseline gated",
                )
            )
        if manifest is None:
            continue
        for suite in manifest.suites:
            if not suite.replays_from_cache:
                continue
            loc = suite.item_scores if isinstance(suite.item_scores, ItemScores) else None
            unreadable = None
            cand = base_s = None
            if loc is not None:
                try:
                    cand = load(repo, module, loc, head)
                    base_s = load(repo, module, loc, base)
                except ScoresError as exc:
                    unreadable = f"item scores unreadable: {exc}"
            missing = missing_meta(cand, loc) if (loc and cand) else []
            for rule in suite.gate:
                problem = unreadable
                if rule.kind in ITEM_RULES and loc is None:
                    problem = "rule needs a structured item_scores location"
                value = (
                    ledger_value(repo, module, rule.ledger_id, head)
                    if rule.kind == "slo_max" and rule.ledger_id
                    else None
                )
                out.append(
                    Inputs(
                        module,
                        suite.name,
                        rule.model_dump(),
                        _scores_json(base_s),
                        _scores_json(cand),
                        value,
                        missing,
                        problem,
                    )
                )
    return out


def decide(inputs: list[Inputs]) -> list[Decision]:
    decisions: list[Decision] = []
    flagged: set[tuple[str, str]] = set()
    for i in inputs:
        rule = GateRule.model_validate(i.rule)
        if i.missing_meta and (i.module, i.suite) not in flagged:
            flagged.add((i.module, i.suite))
            decisions.append(
                Decision(
                    i.module,
                    i.suite,
                    "metadata",
                    "run metadata",
                    "block",
                    f"missing run metadata: {', '.join(i.missing_meta)}",
                )
            )
        if i.problem:
            decisions.append(
                Decision(i.module, i.suite, rule.kind, rule.metric, "block", i.problem)
            )
            continue
        decisions.append(
            evaluate(i.module, i.suite, rule, _scores(i.base), _scores(i.cand), i.ledger_value)
        )
    return decisions


AIMS_CMD = "uv run --frozen aims check --root {root} --no-write"


def aims_decision(repo: Path, rev: str | None = None) -> Decision:
    """Run the governance check on the candidate tree (a temporary worktree for a revision)."""
    template = os.environ.get("RG_AIMS_CMD", AIMS_CMD)
    if rev is None:
        return _aims(repo, repo, template)
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "tree"
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(tree), rev],
            cwd=repo,
            capture_output=True,
            check=True,
        )
        try:
            return _aims(repo, tree, template)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(tree)],
                cwd=repo,
                capture_output=True,
                check=False,
            )


def _aims(repo: Path, tree: Path, template: str) -> Decision:
    cmd = shlex.split(template.format(root=str(tree)))
    try:
        proc = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        return Decision(
            "governance", "aims-check", "aims", "evidence", "block", f"not runnable: {exc}"
        )
    last = (proc.stdout.strip().splitlines() or ["no output"])[-1]
    return Decision(
        "governance",
        "aims-check",
        "aims",
        "evidence",
        "pass" if proc.returncode == 0 else "block",
        last,
    )


def check(
    repo: Path,
    base: str,
    head: str | None = None,
    modules: tuple[str, ...] = MODULES,
    run_aims: bool = True,
) -> Report:
    inputs = collect(repo, base, head, modules)
    decisions = decide(inputs)
    if run_aims:
        decisions.append(aims_decision(repo, head))
    return Report(_named(repo, base), _named(repo, head) if head else "worktree", decisions, inputs)


def _named(repo: Path, rev: str) -> str:
    sha = subprocess.run(
        ["git", "rev-parse", "--short=12", rev],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return f"{rev} ({sha})" if sha and sha != rev else rev


def freeze(report: Report, folder: Path) -> None:
    """Write a replayable case: the inputs and the decisions they produced."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "inputs.json").write_text(
        json.dumps([asdict(i) for i in report.inputs], indent=1, sort_keys=True) + "\n"
    )
    (folder / "decision.json").write_text(
        json.dumps(report.to_json(), indent=1, sort_keys=True) + "\n"
    )
    (folder / "report.md").write_text(report.markdown())


def replay(folder: Path) -> tuple[Report, bool]:
    """Re-decide a frozen case offline; the flag says whether every verdict matches."""
    inputs = [Inputs(**x) for x in json.loads((folder / "inputs.json").read_text())]
    recorded = json.loads((folder / "decision.json").read_text())
    decisions = decide(inputs)
    gov = [Decision(**d) for d in recorded["decisions"] if d["rule"] == "aims"]
    report = Report(recorded["base"], recorded["head"], decisions + gov, inputs)
    same = [(d.module, d.suite, d.rule, d.status) for d in report.decisions] == [
        (d["module"], d["suite"], d["rule"], d["status"]) for d in recorded["decisions"]
    ]
    return report, same
