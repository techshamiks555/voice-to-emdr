"""Serving rows pair every latency with its success share and keep IDs from ES-L101."""

import json

from enterprise_sandbox.cli import load_rows


def test_load_rows_pair_latency_with_success_share(tmp_path):
    raw = tmp_path / "ledger" / "raw" / "load.jsonl"
    raw.parent.mkdir(parents=True)
    meta = {
        "run_date": "2026-11-21T00:00:00Z",
        "git_commit": "abc123def456",
        "hardware": "test CPU",
        "engine": "uvicorn test",
        "config_hash": "0" * 16,
    }
    reqs = [
        {"scenario": "page", "concurrency": 1, "run": run, "i": i, "ms": 10.0 + i, "status": 200}
        for run in range(2)
        for i in range(10)
    ] + [
        {"scenario": "rest", "concurrency": 1, "run": 0, "i": i, "ms": 5.0, "status": s}
        for i, s in enumerate([200, 429, 429, 429])
    ]
    raw.write_text("\n".join(json.dumps(x) for x in [{"meta": meta}, *reqs]) + "\n")
    rows = {r.id: r for r in load_rows(tmp_path)}
    assert rows["ES-L101"].metric.startswith("HTTP 200 share, page")
    assert rows["ES-L101"].value == 1.0 and rows["ES-L101"].ci_high == 1.0
    assert rows["ES-L101"].ci_low < 1.0  # all successes still get a lower bound
    assert "p50" in rows["ES-L102"].metric and rows["ES-L102"].value == 14.5
    assert "p95" in rows["ES-L103"].metric
    assert rows["ES-L104"].value == 0.25 and "rest" in rows["ES-L104"].metric
    assert "concurrency 1" in rows["ES-L104"].hardware
