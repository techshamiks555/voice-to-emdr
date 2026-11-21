import gzip
import json

import pytest

from finetune_eval import coding
from finetune_eval.coding_report import pareto

KNOWN = {"A14", "A1408", "A140801", "A1405", "A140505", "A05", "A0506"}


def test_exact_and_hierarchical_f1_known_answers():
    # One exact hit; one sibling miss that shares the A14 ancestor.
    preds = [["A140801"], ["A140505"]]
    golds = [["A140801"], ["A1408"]]
    s = coding.score(preds, golds, KNOWN)
    assert s.exact_f1 == pytest.approx(2 * 1 / (2 * 1 + 1 + 1))
    # Augmented sets: {A140801, A1408, A14} vs same (3 hits); {A140505, A1405, A14} vs
    # {A1408, A14}: 1 hit, 2 false positives, 1 false negative. Totals 4, 2, 1.
    assert s.hier_f1 == pytest.approx(2 * 4 / (2 * 4 + 2 + 1))
    assert s.invalid_rate == 0.0


def test_invalid_codes_are_counted_and_never_credited():
    s = coding.score([["Z999", "A05"]], [["A05"]], KNOWN)
    assert s.invalid_rate == 0.5 and s.exact_f1 == 1.0


def test_parse_codes():
    assert coding.parse_codes('{"codes": ["a0506", "A05"]}') == ["A0506", "A05"]
    assert coding.parse_codes("not json") is None
    assert coding.parse_codes('{"codes": "A05"}') is None


def test_pareto_front():
    pts = {"fast-bad": (0.2, 100.0), "slow-good": (0.6, 900.0), "dominated": (0.5, 1000.0)}
    assert pareto(pts) == {"fast-bad", "slow-good"}


def test_load_examples_joins_candidates_and_narratives(tmp_path):
    cands = tmp_path / "c.jsonl"
    cands.write_text(
        json.dumps({"report_number": "R1", "gold": ["A05"], "candidates": ["A05", "A14"]}) + "\n"
    )
    data = tmp_path / "d.jsonl.gz"
    with gzip.open(data, "wt") as fh:
        fh.write(
            json.dumps(
                {
                    "report_number": "R1",
                    "mdr_text": [{"text_type_code": coding.DESCRIPTION, "text": "the gear jammed"}],
                }
            )
            + "\n"
        )
    ex = coding.load_examples(cands, [data])
    assert ex == [coding.Example("R1", "the gear jammed", ("A05",), ("A05", "A14"))]
    assert coding.candidate_ceiling(ex) == 1.0
    msgs = coding.prompt(ex[0], {})
    assert "A05" in msgs[1]["content"] and "the gear jammed" in msgs[1]["content"]
    assert coding.schema(ex[0].candidates)["properties"]["codes"]["items"]["enum"] == ["A05", "A14"]


def test_scoring_examples_need_no_narratives_and_match_load_examples(tmp_path):
    cands = tmp_path / "c.jsonl"
    cands.write_text(
        "\n".join(
            json.dumps({"report_number": n, "gold": g, "candidates": c})
            for n, g, c in [
                ("r2", ["A0102"], ["A0102", "A01"]),
                ("r1", ["A01"], ["A01"]),
                ("r2", ["A0103"], ["A0103"]),
                ("r3", ["A01"], ["A01"]),
            ]
        )
    )
    ex = coding.scoring_examples(cands, ["r1", "r2"])
    assert [e.report_number for e in ex] == ["r1", "r2"]
    assert ex[1].gold == ("A0103",) and ex[1].narrative == ""
    ids = tmp_path / "ids.json"
    ids.write_text(json.dumps({"concepts": {"A01": {}, "A0102": {}}, "version": "0.1.0"}))
    assert coding.known_codes(ids) == {"A01", "A0102"}
