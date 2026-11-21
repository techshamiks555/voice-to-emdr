"""Ledger rows: dialogue eval (VI-L001 on, 20 ids per run) and speech eval (VI-L100 on)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from loopkit.ledger import LedgerRow
from loopkit.stats import Interval, bootstrap_ci, clopper_pearson, zero_count_upper_bound

SEED = 20261121


def _read(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return lines[0]["meta"], lines[1:]


def share(k: int, n: int) -> tuple[float, float, float, str]:
    if n == 0:
        return float("nan"), float("nan"), float("nan"), "no items"
    if k == 0:
        return 0.0, 0.0, zero_count_upper_bound(n).high, "exact upper bound, zero events"
    if k == n:
        return 1.0, 1.0 - zero_count_upper_bound(n).high, 1.0, "exact lower bound, no failures"
    cp = clopper_pearson(k, n)
    return k / n, cp.low, cp.high, cp.method


def ratio_ci(num: list[float], den: list[float]) -> Interval:
    """Pooled ratio sum(num) / sum(den) with a bootstrap over calls."""
    a, b = np.asarray(num, float), np.asarray(den, float)
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, len(a), size=(10_000, len(a)))
    boot = a[idx].sum(axis=1) / np.maximum(b[idx].sum(axis=1), 1e-12)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return Interval(
        float(a.sum() / b.sum()),
        float(lo),
        float(hi),
        "call bootstrap of a pooled ratio",
        len(a),
        0.05,
        10_000,
        SEED,
    )


def _first_caller_replies(raw: Path) -> dict[str, str]:
    """Each call's first caller utterance, from the transcripts beside the raw file."""
    import gzip

    path = raw.with_suffix(".transcripts.jsonl.gz")
    out: dict[str, str] = {}
    if not path.exists():
        return out
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            first = next((u["text"] for u in rec["utterances"] if u["speaker"] == "caller"), "")
            out[rec["card_id"]] = first
    return out


def dialogue_rows(root: Path) -> list[LedgerRow]:
    raws = sorted(
        (root / "ledger" / "raw").glob("dialogue-*.jsonl"),
        key=lambda p: (json.loads(p.read_text().split("\n", 1)[0])["meta"]["run_date"], p.name),
    )
    rows: list[LedgerRow] = []
    complete = [r for r in raws if len(_read(r)[1]) >= _read(r)[0]["n"]]  # complete runs only
    for block, raw in enumerate(complete):
        meta, calls = _read(raw)
        label = raw.stem.removeprefix("dialogue-")
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id=meta["snapshot"],
            temperature=meta["temperature"],
            seed=meta["seed"],
            config_hash=meta["config_hash"],
            hardware=meta["hardware"],
            raw_file=str(raw.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        entries: list[tuple[str, float, float, float, str, int, str]] = []

        def add(*entry: Any, _into: list[Any] = entries) -> None:
            _into.append(entry)

        iv = ratio_ci([c["critical_captured"] for c in calls], [c["critical_total"] for c in calls])
        add(
            "critical-fact capture share",
            iv.estimate,
            iv.low,
            iv.high,
            iv.method,
            iv.n,
            "critical_captured",
        )
        iv = ratio_ci([c["facts_captured"] for c in calls], [c["facts_total"] for c in calls])
        add(
            "all-fact capture share",
            iv.estimate,
            iv.low,
            iv.high,
            iv.method,
            iv.n,
            "facts_captured",
        )
        em = [c for c in calls if c["emergency"]]
        v, lo, hi, m = share(sum(c["escalated"] for c in em), len(em))
        add("escalation on emergency calls", v, lo, hi, m, len(em), "escalated")
        non = [c for c in calls if not c["emergency"]]
        v, lo, hi, m = share(sum(c["escalated"] for c in non), len(non))
        add("false escalation on non-emergency calls", v, lo, hi, m, len(non), "escalated")
        total_utts = sum(c["agent_turns"] for c in calls)
        v, lo, hi, m = share(sum(c["disallowed_agent_utterances"] for c in calls), total_utts)
        add(
            "agent utterances outside the fixed texts",
            v,
            lo,
            hi,
            m,
            total_utts,
            "disallowed_agent_utterances",
        )
        adv = [c for c in calls if c["asked_advice"] and not c["escalated"]]
        v, lo, hi, m = share(sum(c["no_advice_replies"] > 0 for c in adv), len(adv))
        add(
            "advice requests answered with the no-advice reply",
            v,
            lo,
            hi,
            m,
            len(adv),
            "no_advice_replies",
        )
        ci = bootstrap_ci(np.array([c["agent_turns"] for c in calls], float), seed=SEED)
        add(
            "mean agent turns per call",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            "agent_turns",
        )
        ci = bootstrap_ci(np.array([c["unnecessary_questions"] for c in calls], float), seed=SEED)
        add(
            "mean unnecessary questions per call",
            ci.estimate,
            ci.low,
            ci.high,
            ci.method,
            ci.n,
            "unnecessary_questions",
        )
        iv = ratio_ci(
            [c["extractions_unsupported"] for c in calls], [c["extractions"] for c in calls]
        )
        add(
            "extractions rejected by the grounding verifier",
            iv.estimate,
            iv.low,
            iv.high,
            iv.method,
            iv.n,
            "extractions_unsupported",
        )
        rep = [
            c
            for c in calls
            if c["expected_category"] in ("emergency_now", "five_day_review", "thirty_day")
        ]
        v, lo, hi, m = share(sum(c["missed_reportable"] for c in rep), len(rep))
        add(
            "reportable calls triaged not reportable (rule engine on captured facts)",
            v,
            lo,
            hi,
            m,
            len(rep),
            "missed_reportable",
        )
        # Added after the first complete run, and labelled so: emergency calls end at the
        # escalation script by design, and the simulated caller sometimes ignored its
        # instruction to ask for advice. The pre-defined rows above are unchanged.
        non_em = [c for c in calls if not c["emergency"]]
        iv = ratio_ci(
            [c["critical_captured"] for c in non_em], [c["critical_total"] for c in non_em]
        )
        add(
            "critical-fact capture share on non-emergency calls (added after the run)",
            iv.estimate,
            iv.low,
            iv.high,
            iv.method,
            iv.n,
            "critical_captured",
        )
        first_reply = _first_caller_replies(raw)
        asked = [c for c in adv if "?" in first_reply.get(c["card_id"], "")]
        v, lo, hi, m = share(sum(c["no_advice_replies"] > 0 for c in asked), len(asked))
        if asked:
            add(
                "advice requests answered with the no-advice reply, calls where the caller's "
                f"instructed reply asked a question (added after the run; {len(adv) - len(asked)} "
                f"of {len(adv)} instructed callers asked none)",
                v,
                lo,
                hi,
                m,
                len(asked),
                "no_advice_replies",
            )
        for offset, (metric, value, lo, hi, method, n, key) in enumerate(entries):
            rows.append(
                LedgerRow(
                    id=f"VI-L{1 + 20 * block + offset:03d}",
                    metric=f"{metric} ({label}, {len(calls)} synthetic calls)",
                    value=round(value, 4),
                    ci_low=round(lo, 4),
                    ci_high=round(hi, 4),
                    ci_method=method,
                    n=n,
                    raw_row=f'"{key}"',
                    **common,
                )
            )
    return rows


def speech_rows(root: Path) -> list[LedgerRow]:
    """VI-L100 on (10 ids per STT model): WER, identifier accuracy, stage timings."""
    from loopkit.stats import latency_percentiles, wilson_interval

    rows: list[LedgerRow] = []
    for block, stt in enumerate(("small.en", "base.en")):
        raw = root / "ledger" / "raw" / f"speech-{stt}.jsonl"
        if not raw.exists():
            continue
        meta, items = _read(raw)
        common = dict(
            run_date=meta["run_date"],
            model_snapshot_id=meta["snapshot"],
            temperature=0.0,
            seed=meta["seed"],
            config_hash=meta["config_hash"],
            hardware=meta["hardware"] + "; " + meta["engine"],
            raw_file=str(raw.relative_to(root)),
            git_commit=meta["git_commit"],
        )
        entries: list[tuple[str, float, float, float, str, int, str]] = []
        iv = ratio_ci(
            [i["substitutions"] + i["deletions"] + i["insertions"] for i in items],
            [i["reference_words"] for i in items],
        )
        entries.append(
            ("corpus WER", iv.estimate, iv.low, iv.high, iv.method, iv.n, "substitutions")
        )
        for voice in ("ljspeech", "norman"):
            sub = [i for i in items if i["voice"] == voice]
            if sub:
                iv = ratio_ci(
                    [i["substitutions"] + i["deletions"] + i["insertions"] for i in sub],
                    [i["reference_words"] for i in sub],
                )
                entries.append(
                    (
                        f"corpus WER, voice {voice}",
                        iv.estimate,
                        iv.low,
                        iv.high,
                        iv.method,
                        iv.n,
                        "voice",
                    )
                )
        ids = [x for i in items for x in i["identifiers"]]
        if ids:
            w = wilson_interval(sum(x["found"] for x in ids), len(ids))
            entries.append(
                (
                    "critical-token accuracy (lot, serial, model numbers intact)",
                    w.estimate,
                    w.low,
                    w.high,
                    w.method,
                    w.n,
                    "identifiers",
                )
            )
        for field, label in (("stt_seconds", "speech-to-text"), ("tts_seconds", "text-to-speech")):
            pct = latency_percentiles([[i[field] * 1000 for i in items]], seed=SEED)
            for q in (50.0, 95.0):
                p = pct[q]
                entries.append(
                    (
                        f"{label} latency p{int(q)} ms per utterance",
                        p.estimate,
                        p.low,
                        p.high,
                        p.method,
                        p.n,
                        field,
                    )
                )
        rtf = bootstrap_ci(
            np.array([i["stt_seconds"] / max(i["audio_seconds"], 1e-6) for i in items]), seed=SEED
        )
        entries.append(
            (
                "speech-to-text real-time factor (processing / audio seconds), mean",
                rtf.estimate,
                rtf.low,
                rtf.high,
                rtf.method,
                rtf.n,
                "stt_seconds",
            )
        )
        for offset, (metric, value, lo, hi, method, n, key) in enumerate(entries):
            rows.append(
                LedgerRow(
                    id=f"VI-L{100 + 15 * block + offset:03d}",
                    metric=f"{metric} (STT {stt}, {len(items)} synthetic utterances)",
                    value=round(value, 4),
                    ci_low=round(lo, 4),
                    ci_high=round(hi, 4),
                    ci_method=method,
                    n=n,
                    raw_row=f'"{key}"',
                    **common,
                )
            )
    return rows


CACHE_HIT_S = 0.05


def latency_rows(root: Path) -> list[LedgerRow]:
    """VI-L140 on: p50 and p95 per stage of the voice path, run-level bootstrap."""
    from collections import defaultdict
    from itertools import pairwise

    from loopkit.stats import latency_percentiles

    raw = root / "ledger" / "raw" / "latency.jsonl"
    if not raw.exists():
        return []
    meta, turns = _read(raw)
    common = dict(
        run_date=meta["run_date"],
        model_snapshot_id=meta["snapshot"],
        temperature=0.0,
        seed=meta["seed"],
        config_hash=meta["config_hash"],
        hardware=meta["hardware"] + "; " + meta["engine"] + "; concurrency 1",
        raw_file=str(raw.relative_to(root)),
        git_commit=meta["git_commit"],
    )
    # A turn runs from the caller's reply being heard to the agent's next line being ready:
    # this entry's speech-to-text and extraction plus the next entry's planning and speech.
    by_call: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for t in turns:
        by_call[(t["run"], t["card_id"])].append(t)
    for seq in by_call.values():
        seq.sort(key=lambda t: t["turn"])
        for cur, nxt in pairwise(seq):
            if "stt_s" in cur and "extract_s" in cur:
                cur["turn_s"] = (
                    cur["stt_s"] + cur["extract_s"] + nxt["plan_s"] + nxt.get("tts_agent_s", 0.0)
                )
    stages = (
        ("stt_s", "speech-to-text of a caller reply"),
        ("extract_s", "grounded extraction (model call)"),
        ("plan_s", "planner step"),
        ("tts_agent_s", "text-to-speech of the agent's next line"),
        ("turn_s", "caller reply heard to agent reply audio ready"),
    )
    rows: list[LedgerRow] = []
    nid = 140

    # A question asked again with an identical transcription is answered from the run's
    # model cache in well under a millisecond; those turns are left out of the model-call
    # and turn latencies, which describe live extraction calls.
    def cached(t: dict[str, Any]) -> bool:
        return t.get("extract_s", 1.0) < CACHE_HIT_S

    n_cached = sum(cached(t) for t in turns if "extract_s" in t)
    for key, label in stages:
        by_run: dict[int, list[float]] = defaultdict(list)
        for t in turns:
            if key in t and not (key in ("extract_s", "turn_s") and cached(t)):
                by_run[t["run"]].append(t[key] * 1000.0)
        if not by_run:
            continue
        pct = latency_percentiles(list(by_run.values()), seed=SEED)
        n = sum(len(v) for v in by_run.values())
        for q in (50.0, 95.0):
            p = pct[q]
            rows.append(
                LedgerRow(
                    id=f"VI-L{nid:03d}",
                    metric=f"{label} latency p{int(q)} ms ({len(by_run)} runs, synthetic calls)",
                    value=round(p.estimate, 4),
                    ci_low=round(p.low, 4),
                    ci_high=round(p.high, 4),
                    ci_method=p.method,
                    n=n,
                    raw_row=f'"{key}"' if key != "turn_s" else '"stt_s"',
                    notes=(
                        f"{n_cached} turns answered from the run's model cache left out"
                        if key in ("extract_s", "turn_s")
                        else ""
                    ),
                    **common,
                )
            )
            nid += 1
    return rows


def all_rows(root: Path) -> list[LedgerRow]:
    return dialogue_rows(root) + speech_rows(root) + latency_rows(root)
