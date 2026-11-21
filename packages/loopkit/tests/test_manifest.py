"""Eval manifests: plain paths and structured item-score locations both validate."""

import pytest
from pydantic import ValidationError

from loopkit.manifest import ItemScores, Manifest


def test_item_scores_may_be_a_path_or_a_location():
    m = Manifest.model_validate(
        {
            "module": "m",
            "ledger_prefix": "OS",
            "suites": [
                {"name": "a", "description": "d", "metrics": ["x"], "item_scores": "raw.jsonl"},
                {
                    "name": "b",
                    "description": "d",
                    "metrics": ["recall"],
                    "item_scores": {
                        "file": "raw.jsonl",
                        "key": ["qid"],
                        "score": "recall",
                        "where": {"strategy": "bm25"},
                        "meta_required": ["snapshot"],
                    },
                    "gate": [
                        {"kind": "slo_max", "metric": "p95", "threshold": 5, "ledger_id": "X"}
                    ],
                },
            ],
        }
    )
    assert m.suites[0].item_scores == "raw.jsonl"
    loc = m.suites[1].item_scores
    assert isinstance(loc, ItemScores) and loc.where == {"strategy": "bm25"}
    assert m.suites[1].gate[0].ledger_id == "X"


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        ItemScores.model_validate({"file": "f", "key": ["k"], "score": "s", "typo": 1})
