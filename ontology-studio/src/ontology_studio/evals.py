"""Build and edit evals on the real release: change gates, impact analysis, reproducibility.

- Gate eval: seeded invalid change requests of nine kinds, on seeded real codes, must
  all be rejected; seeded valid requests must pass (false rejects are counted).
- Impact eval: seeded changes are applied to a candidate; the consumer contracts that
  actually fail are compared with the contracts the impact analysis predicted.
- Reproducibility: the release is rebuilt from pinned sources and its chain, and the hash
  compared with the committed index.

Raw rows hold codes and outcomes only. Ledger rows are recomputed from them offline.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from loopkit.ledger import LedgerRow, upsert_rows
from loopkit.stats import clopper_pearson, zero_count_upper_bound
from ontology_studio.changes import ChangeRequest
from ontology_studio.impact import check_contracts, load_contracts
from ontology_studio.release import ids_pack
from ontology_studio.search import concept_rows
from ontology_studio.studio import Studio

SEED = 20261120


def _cr(cr_id: str, ops: list[dict[str, Any]], base: str) -> ChangeRequest:
    return ChangeRequest.model_validate(
        {
            "cr_id": cr_id,
            "base_release": base,
            "author_id": "eval:seeded",
            "author_type": "human",
            "rationale": "seeded change for the gate and impact evals",
            "operations": ops,
        }
    )


def seeded_gate_cases(studio: Studio, per_kind: int = 3, seed: int = SEED) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    version = studio.current
    assert version is not None
    rows = concept_rows(studio.store_for(version))
    with_parent = sorted(c for c, r in rows.items() if r.get("broader"))
    contract_codes = sorted({e.code for e in load_contracts(studio.contracts_dir)})
    cases = []
    for i in range(per_kind):
        child = rng.choice(with_parent)
        parent = rows[child]["broader"][0].rsplit(":", 1)[-1]
        used = rng.choice(contract_codes)
        any_code = rng.choice(sorted(rows))
        fresh = f"A99{i:02d}"
        invalid = {
            "cycle": [{"op": "move", "code": parent, "broader": [child]}],
            "dangling_mapping": [
                {
                    "op": "add_mapping",
                    "code": any_code,
                    "target": f"A98{i:02d}01",
                    "relation": "closeMatch",
                }
            ],
            "duplicate_pref_label": [
                {
                    "op": "add_concept",
                    "code": any_code,
                    "pref_label": "seeded duplicate",
                    "definition": "seeded",
                }
            ],
            "delete_used_concept": [{"op": "delete_concept", "code": used}],
            "deprecate_used_without_replacement": [{"op": "deprecate", "code": used}],
            "empty_definition": [
                {"op": "add_concept", "code": fresh, "pref_label": "seeded", "definition": ""}
            ],
            "missing_replacement": [
                {"op": "deprecate", "code": any_code, "replaced_by": f"A97{i:02d}01"}
            ],
            "synonym_equals_label": [
                {
                    "op": "set_label",
                    "code": any_code,
                    "label": rows[any_code]["prefLabel"][0],
                    "kind": "alt",
                }
            ],
            "conflicting_synonym_scopes": [
                {
                    "op": "set_label",
                    "code": any_code,
                    "label": f"seeded scoped synonym {i}",
                    "kind": "alt",
                    "scope": "exact",
                },
                {
                    "op": "set_label",
                    "code": any_code,
                    "label": f"seeded scoped synonym {i}",
                    "kind": "alt",
                    "scope": "broad",
                },
            ],
        }
        for kind, ops in invalid.items():
            cases.append({"case": f"{kind}-{i}", "kind": kind, "expected": "reject", "ops": ops})
        valid = {
            "add_alt_label": [
                {"op": "set_label", "code": any_code, "label": f"seeded synonym {i}", "kind": "alt"}
            ],
            "add_concept": [
                {
                    "op": "add_concept",
                    "code": fresh,
                    "pref_label": f"seeded concept {i}",
                    "definition": "A seeded concept added by the gate eval.",
                    "broader": [parent],
                }
            ],
            "deprecate_with_replacement": [
                {"op": "deprecate", "code": child, "replaced_by": parent}
            ]
            if child not in contract_codes
            else [
                {"op": "set_label", "code": child, "label": f"seeded synonym b{i}", "kind": "alt"}
            ],
            "add_scoped_synonym": [
                {
                    "op": "set_label",
                    "code": any_code,
                    "label": f"seeded exact synonym {i}",
                    "kind": "alt",
                    "scope": "exact",
                }
            ],
        }
        for kind, ops in valid.items():
            cases.append({"case": f"{kind}-{i}", "kind": kind, "expected": "accept", "ops": ops})
    return cases


def run_gate_eval(studio: Studio, out: Path, meta: dict[str, Any]) -> list[dict[str, Any]]:
    version = studio.current
    assert version is not None
    results = []
    for case in seeded_gate_cases(studio):
        v = studio.validate(_cr(f"cr-eval-{case['case'].replace('_', '-')}", case["ops"], version))
        results.append(
            {
                "case": case["case"],
                "kind": case["kind"],
                "expected": case["expected"],
                "rejected": not v.passed,
                "gates_failed": sorted(v.gates.failures),
                "ontology_version": version,
            }
        )
    _write(out, meta, results)
    return results


def seeded_impact_cases(
    studio: Studio, n_random: int = 6, seed: int = SEED
) -> list[dict[str, Any]]:
    rng = random.Random(seed + 1)
    version = studio.current
    assert version is not None
    rows = concept_rows(studio.store_for(version))
    expectations = load_contracts(studio.contracts_dir)
    cases = []
    for e in expectations:
        cases.append(
            {
                "case": f"deprecate-{e.code}",
                "ops": [
                    {"op": "deprecate", "code": e.code, "replaced_by": e.broader or e.code[:3]}
                ],
            }
        )
        if e.broader:
            cases.append(
                {
                    "case": f"move-{e.code}",
                    "ops": [{"op": "move", "code": e.code, "broader": [e.code[0] + "01"]}],
                }
            )
            cases.append(
                {
                    "case": f"alt-label-{e.code}",
                    "ops": [
                        {
                            "op": "set_label",
                            "code": e.code,
                            "label": "seeded synonym",
                            "kind": "alt",
                        }
                    ],
                }
            )
    for code in rng.sample(sorted(c for c, r in rows.items() if r.get("broader")), n_random):
        parent = rows[code]["broader"][0].rsplit(":", 1)[-1]
        cases.append(
            {
                "case": f"deprecate-random-{code}",
                "ops": [{"op": "deprecate", "code": code, "replaced_by": parent}],
            }
        )
    return cases


def run_impact_eval(studio: Studio, out: Path, meta: dict[str, Any]) -> list[dict[str, Any]]:
    version = studio.current
    assert version is not None
    expectations = load_contracts(studio.contracts_dir)
    base_fail = set(check_contracts(ids_pack(studio.store_for(version), version), expectations))
    results = []
    for case in seeded_impact_cases(studio):
        v = studio.validate(_cr(f"cr-impact-{case['case'].lower()}", case["ops"], version))
        actual = set(check_contracts(ids_pack(v.candidate, "candidate"), expectations)) - base_fail
        predicted = set(v.impact.contracts)
        results.append(
            {
                "case": case["case"],
                "predicted": sorted(predicted),
                "actual": sorted(actual),
                "ontology_version": version,
            }
        )
    _write(out, meta, results)
    return results


def run_repro_eval(
    studio: Studio, out: Path, meta: dict[str, Any], n: int = 3
) -> list[dict[str, Any]]:
    version = studio.current
    assert version is not None
    results = []
    for i in range(n):
        ok, rebuilt, expected = Studio(studio.root).check(version)
        results.append(
            {
                "rebuild": i,
                "matches": ok,
                "rebuilt": rebuilt,
                "expected": expected,
                "ontology_version": version,
            }
        )
    _write(out, meta, results)
    return results


def _write(out: Path, meta: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"meta": meta}, sort_keys=True)
        + "\n"
        + "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    )


def _load(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return lines[0]["meta"], lines[1:]


def ledger_rows(module_root: Path, version: str) -> list[LedgerRow]:
    rows: list[LedgerRow] = []
    gates = module_root / "ledger" / "raw" / f"gates-{version}.jsonl"
    impact = module_root / "ledger" / "raw" / f"impact-{version}.jsonl"
    if gates.exists():
        meta, res = _load(gates)
        common = _common(meta, gates, module_root)
        planted = [r for r in res if r["expected"] == "reject"]
        caught = sum(r["rejected"] for r in planted)
        ci = clopper_pearson(caught, len(planted))
        rows.append(
            LedgerRow(
                id="OS-L001",
                metric="seeded invalid change requests rejected (share of planted)",
                value=round(ci.estimate, 4),
                ci_low=round(ci.low, 4),
                ci_high=round(ci.high, 4),
                ci_method=ci.method,
                n=len(planted),
                raw_row='"expected": "reject"',
                **common,
            )
        )
        valid = [r for r in res if r["expected"] == "accept"]
        false_rejects = sum(r["rejected"] for r in valid)
        if false_rejects == 0:
            ub = zero_count_upper_bound(len(valid))
            lo, hi, method = 0.0, ub.high, ub.method
        else:
            cp = clopper_pearson(false_rejects, len(valid))
            lo, hi, method = cp.low, cp.high, cp.method
        rows.append(
            LedgerRow(
                id="OS-L002",
                metric="false rejects of seeded valid change requests (share)",
                value=round(false_rejects / len(valid), 4),
                ci_low=round(lo, 4),
                ci_high=round(hi, 4),
                ci_method=method,
                n=len(valid),
                raw_row='"expected": "accept"',
                **common,
            )
        )
    repro = module_root / "ledger" / "raw" / f"repro-{version}.jsonl"
    if repro.exists():
        meta, res = _load(repro)
        matches = sum(r["matches"] for r in res)
        cp = clopper_pearson(matches, len(res))
        rows.append(
            LedgerRow(
                id="OS-L005",
                metric="independent rebuilds reproducing the release hash (share)",
                value=round(cp.estimate, 4),
                ci_low=round(cp.low, 4),
                ci_high=round(cp.high, 4),
                ci_method=cp.method,
                n=len(res),
                raw_row='"matches"',
                **_common(meta, repro, module_root),
            )
        )
    first = module_root / "ledger" / "raw" / f"impact-{version}-v1.jsonl"
    if first.exists():
        rows += _impact_rows(first, module_root, ("OS-L006", "OS-L007"), "first version")
    if impact.exists():
        meta, res = _load(impact)
        common = _common(meta, impact, module_root)
        tp = sum(len(set(r["predicted"]) & set(r["actual"])) for r in res)
        fp = sum(len(set(r["predicted"]) - set(r["actual"])) for r in res)
        fn = sum(len(set(r["actual"]) - set(r["predicted"])) for r in res)
        rec = clopper_pearson(tp, tp + fn) if tp + fn else None
        prec = clopper_pearson(tp, tp + fp) if tp + fp else None
        if rec is not None:
            rows.append(
                LedgerRow(
                    id="OS-L003",
                    metric="impact analysis recall: failing consumer contracts that were predicted",
                    value=round(rec.estimate, 4),
                    ci_low=round(rec.low, 4),
                    ci_high=round(rec.high, 4),
                    ci_method=rec.method,
                    n=tp + fn,
                    raw_row='"actual"',
                    **common,
                )
            )
        if prec is not None:
            rows.append(
                LedgerRow(
                    id="OS-L004",
                    metric="impact analysis precision: predicted contracts that actually failed",
                    value=round(prec.estimate, 4),
                    ci_low=round(prec.low, 4),
                    ci_high=round(prec.high, 4),
                    ci_method=prec.method,
                    n=tp + fp,
                    raw_row='"predicted"',
                    **common,
                )
            )
    return rows


def _impact_rows(raw: Path, module_root: Path, ids: tuple[str, str], label: str) -> list[LedgerRow]:
    meta, res = _load(raw)
    common = _common(meta, raw, module_root)
    tp = sum(len(set(r["predicted"]) & set(r["actual"])) for r in res)
    fp = sum(len(set(r["predicted"]) - set(r["actual"])) for r in res)
    fn = sum(len(set(r["actual"]) - set(r["predicted"])) for r in res)
    rec, prec = clopper_pearson(tp, tp + fn), clopper_pearson(tp, tp + fp)
    return [
        LedgerRow(
            id=ids[0],
            metric=f"impact analysis recall ({label})",
            value=round(rec.estimate, 4),
            ci_low=round(rec.low, 4),
            ci_high=round(rec.high, 4),
            ci_method=rec.method,
            n=tp + fn,
            raw_row='"actual"',
            **common,
        ),
        LedgerRow(
            id=ids[1],
            metric=f"impact analysis precision ({label})",
            value=round(prec.estimate, 4),
            ci_low=round(prec.low, 4),
            ci_high=round(prec.high, 4),
            ci_method=prec.method,
            n=tp + fp,
            raw_row='"predicted"',
            **common,
        ),
    ]


def _common(meta: dict[str, Any], raw: Path, module_root: Path) -> dict[str, Any]:
    return dict(
        run_date=meta["run_date"],
        model_snapshot_id="n/a (deterministic code)",
        temperature=None,
        seed=SEED,
        config_hash=meta["config_hash"],
        hardware=meta["hardware"],
        raw_file=str(raw.relative_to(module_root)),
        git_commit=meta["git_commit"],
    )


def write_ledger(module_root: Path, version: str) -> list[LedgerRow]:
    rows = ledger_rows(module_root, version)
    if rows:
        upsert_rows(module_root / "ledger" / "ledger.jsonl", rows)
    return rows
