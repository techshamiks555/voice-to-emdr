"""Gate rules and the gate over a small throwaway git repository (fixtures)."""

import json
import subprocess

import pytest

from loopkit.manifest import GateRule
from release_gate.gate import check, freeze, replay
from release_gate.rules import evaluate
from release_gate.scores import Scores


def S(items, meta=None):
    return Scores(dict(items), meta or {}, "test")


BASE = {f"q{i}": float(i % 2) for i in range(200)}  # half the items succeed


def drop(items, n):
    out = dict(items)
    for k in [k for k, v in items.items() if v == 1.0][:n]:
        out[k] = 0.0
    return out


def test_paired_bootstrap_blocks_a_clear_drop_and_passes_no_change():
    rule = GateRule(kind="paired_bootstrap", metric="acc")
    assert evaluate("m", "s", rule, S(BASE), S(drop(BASE, 30))).status == "block"
    assert evaluate("m", "s", rule, S(BASE), S(BASE)).status == "pass"
    lower = GateRule(kind="paired_bootstrap", metric="latency", direction="lower_is_better")
    slower = {k: v + 1.0 for k, v in BASE.items()}
    assert evaluate("m", "s", lower, S(BASE), S(slower)).status == "block"


def test_eprocess_zero_misses_slo_and_fail_closed_cases():
    e = GateRule(kind="eprocess", metric="acc")
    assert evaluate("m", "s", e, S(BASE), S(drop(BASE, 60))).status == "block"
    assert evaluate("m", "s", e, S(BASE), S(BASE)).status == "pass"
    z = GateRule(kind="zero_misses", metric="ok")
    allok = {k: 1.0 for k in BASE}
    assert evaluate("m", "s", z, S(allok), S(allok)).status == "pass"
    one_miss = {**allok, "q3": 0.0}
    assert evaluate("m", "s", z, S(allok), S(one_miss)).status == "block"
    lost = {k: v for k, v in allok.items() if k != "q5"}
    assert evaluate("m", "s", z, S(allok), S(lost)).status == "block"
    slo = GateRule(kind="slo_max", metric="p95", threshold=100.0)
    assert evaluate("m", "s", slo, None, None, ledger_value=99.0).status == "pass"
    assert evaluate("m", "s", slo, None, None, ledger_value=101.0).status == "block"
    assert evaluate("m", "s", slo, None, None).status == "block"
    p = GateRule(kind="paired_bootstrap", metric="acc")
    assert evaluate("m", "s", p, None, S(BASE)).status == "block"
    assert evaluate("m", "s", p, S({"a": 1.0}), S({"a": 1.0})).status == "block"


MANIFEST = """module: mod
ledger_prefix: OS
suites:
  - name: acc
    description: accuracy per item
    metrics: [acc]
    item_scores:
      file: ledger/raw/results.jsonl
      key: [qid]
      score: correct
      meta_required: [snapshot]
    gate:
      - kind: paired_bootstrap
        metric: acc
"""


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def write_results(repo, items, meta):
    raw = repo / "mod" / "ledger" / "raw" / "results.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"meta": meta}] + [{"qid": k, "correct": bool(v)} for k, v in items.items()]
    raw.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.invalid")
    git(tmp_path, "config", "user.name", "test")
    (tmp_path / "mod").mkdir()
    (tmp_path / "mod" / "evals.yaml").write_text(MANIFEST)
    write_results(tmp_path, BASE, {"snapshot": "ollama/x@sha256:abc#q4"})
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def test_gate_blocks_a_regression_and_missing_metadata_and_replays(repo, tmp_path):
    assert not check(repo, "HEAD", None, ("mod",), run_aims=False).blocked
    write_results(repo, drop(BASE, 40), {"snapshot": "ollama/x@sha256:abc#q4"})
    report = check(repo, "HEAD", None, ("mod",), run_aims=False)
    assert report.blocked and report.decisions[0].rule == "paired_bootstrap"
    case = tmp_path / "case"
    freeze(report, case)
    replayed, same = replay(case)
    assert same and replayed.blocked
    write_results(repo, BASE, {"snapshot": ""})
    report = check(repo, "HEAD", None, ("mod",), run_aims=False)
    assert [d.rule for d in report.decisions if d.status == "block"] == ["metadata"]


def test_validation_catches_large_drops_and_passes_identical_changes():
    from release_gate.validate import run, summary

    gates = S({f"c{i}": 1.0 for i in range(10)})
    rows = summary(run(S(BASE, {"snapshot": "x"}), gates, trials=3, drop_sizes=(0.1,)))
    by = {(r["kind"], r["planted"]): r for r in rows}
    assert by[("drop", True)]["blocked"] == 3
    assert by[("missing_metadata", True)]["blocked"] == 3
    assert by[("zero_tolerance_miss", True)]["blocked"] == 3
    assert by[("identical", False)]["blocked"] == 0
    assert by[("reordered", False)]["blocked"] == 0


def test_review_regressions_fail_closed():
    from release_gate.rules import sign_test_p

    paired = GateRule(kind="paired_bootstrap", metric="acc")
    half = {k: v for k, v in BASE.items() if v == 1.0}
    assert evaluate("m", "s", paired, S(BASE), S(half)).status == "block"  # dropped items
    zero = GateRule(kind="zero_misses", metric="ok")
    assert evaluate("m", "s", zero, None, S({})).status == "block"  # empty candidate
    assert sign_test_p(4, 0) == 1 / 16 and sign_test_p(0, 0) == 1.0
    ones = {f"q{i}": 1.0 for i in range(624)}
    four_lost = {**ones, **{f"q{i}": 0.0 for i in range(4)}}
    six_lost = {**ones, **{f"q{i}": 0.0 for i in range(6)}}
    assert evaluate("m", "s", paired, S(ones), S(four_lost)).status == "pass"  # p = 0.0625
    assert evaluate("m", "s", paired, S(ones), S(six_lost)).status == "block"  # p = 0.0156


def test_candidate_cannot_switch_its_own_gate_off(repo):
    (repo / "mod" / "evals.yaml").write_text(
        MANIFEST.replace(
            "    gate:\n      - kind: paired_bootstrap\n        metric: acc\n", "    gate: []\n"
        )
    )
    report = check(repo, "HEAD", None, ("mod",), run_aims=False)
    assert report.blocked
    assert "removed" in report.decisions[0].detail


def test_composite_keys_do_not_collide():
    from loopkit.manifest import ItemScores
    from release_gate.scores import parse

    rows = [{"a": "x|y", "b": "z", "s": 1}, {"a": "x", "b": "y|z", "s": 0}]
    text = "\n".join(json.dumps(r) for r in rows)
    out = parse(text, ItemScores(file="f", key=["a", "b"], score="s"))
    assert len(out.items) == 2
