"""Bundles detect changed artifacts; the canary rolls back a faulty candidate."""

import json

from release_gate.bundle import make, verify
from release_gate.canary import CanaryPlan, run_canary
from release_gate.demo import PROMPTS, SCHEMA, _serve, stub


def test_bundle_hash_and_verification(tmp_path):
    mod = tmp_path / "mod"
    (mod / "ledger" / "raw").mkdir(parents=True)
    (mod / "pyproject.toml").write_text('[project]\nname = "m"\nversion = "1.2.3"\n')
    (mod / "evals.yaml").write_text("module: mod\nledger_prefix: OS\n")
    (mod / "ledger" / "ledger.jsonl").write_text("{}\n")
    (mod / "ledger" / "raw" / "r.jsonl").write_text('{"meta": {}}\n')
    (tmp_path / "uv.lock").write_text("lock")
    b = make(tmp_path, "mod", {"blocked": False, "decisions": [1, 2]})
    assert b["version"] == "1.2.3" and len(b["artifacts"]) == 3 and verify(tmp_path, b) == []
    (mod / "ledger" / "raw" / "r.jsonl").write_text('{"meta": {"changed": true}}\n')
    assert verify(tmp_path, b) == ["mod/ledger/raw/r.jsonl: changed since the bundle was made"]
    tampered = json.loads(json.dumps(b))
    tampered["version"] = "9.9.9"
    assert "bundle hash does not match its content" in verify(tmp_path, tampered)


def test_canary_rolls_back_a_faulty_candidate_and_holds_a_healthy_one():
    plan = CanaryPlan(steps=(0.25, 1.0), requests_per_step=60)
    base, base_url = _serve(stub(0.0, 1))
    bad, bad_url = _serve(stub(0.5, 2))
    good, good_url = _serve(stub(0.0, 3))
    try:
        faulty = run_canary(base_url, bad_url, PROMPTS, SCHEMA, plan)
        healthy = run_canary(base_url, good_url, PROMPTS, SCHEMA, plan)
    finally:
        for s in (base, bad, good):
            s.should_exit = True
    assert faulty.outcome == "rolled_back" and faulty.events[-1]["event"] == "rollback"
    assert healthy.outcome == "awaiting_approval"
