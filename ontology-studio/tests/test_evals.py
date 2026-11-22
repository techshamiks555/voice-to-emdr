"""Gate, impact and reproducibility evals on the synthetic fixture, and their ledger rows."""

import json

from ontology_studio import evals
from ontology_studio.studio import Studio

META = {
    "run_date": "2026-11-21T00:00:00Z",
    "config_hash": "0123456789abcdef",
    "hardware": "test machine",
    "git_commit": "a3f2df0",
}


def test_gate_eval_rejects_every_seeded_invalid_request(module_root):
    st = Studio(module_root)
    st.init()
    raw = module_root / "ledger" / "raw" / "gates-0.1.0.jsonl"
    results = evals.run_gate_eval(st, raw, META)
    invalid = [r for r in results if r["expected"] == "reject"]
    valid = [r for r in results if r["expected"] == "accept"]
    assert len(invalid) == 27 and all(r["rejected"] for r in invalid)
    assert len(valid) == 12 and not any(r["rejected"] for r in valid)
    rows = {r.id: r for r in evals.ledger_rows(module_root, "0.1.0")}
    assert rows["OS-L001"].value == 1.0 and rows["OS-L001"].n == 27
    assert rows["OS-L002"].value == 0.0 and rows["OS-L002"].ci_high > 0
    assert "Synthetic" not in raw.read_text()  # codes and outcomes only


def test_impact_and_reproducibility_evals(module_root):
    st = Studio(module_root)
    st.init()
    raw = module_root / "ledger" / "raw"
    results = evals.run_impact_eval(st, raw / "impact-0.1.0.jsonl", META)
    missed = [r for r in results if set(r["actual"]) - set(r["predicted"])]
    assert not missed
    assert any(r["actual"] for r in results)
    repro = evals.run_repro_eval(st, raw / "repro-0.1.0.jsonl", META, n=2)
    assert all(r["matches"] for r in repro)
    rows = {r.id: r for r in evals.ledger_rows(module_root, "0.1.0")}
    assert rows["OS-L003"].value == 1.0 and rows["OS-L005"].value == 1.0
    first = json.loads((raw / "impact-0.1.0.jsonl").read_text().splitlines()[1])
    assert set(first) == {"case", "predicted", "actual", "ontology_version"}
