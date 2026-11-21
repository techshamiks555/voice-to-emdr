"""`voice`: dialogue eval, speech eval, latency, ledger."""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from loopkit import hardware
from loopkit.cache import canonical_json
from loopkit.client import ModelClient
from loopkit.ledger import upsert_rows, utc_now

MODELS = {
    "qwen3-4b": "ollama/qwen3:4b@sha256:"
    "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7#Q4_K_M",
    "llama3.2-3b": "ollama/llama3.2:3b@sha256:"
    "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72#Q4_K_M",
    "llama3.1-8b": "ollama/llama3.1:8b@sha256:"
    "46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e#Q4_K_M",
}


def module_root() -> Path:
    here = Path.cwd()
    for cand in (here, here / "voice-intake"):
        if (cand / "evals.yaml").exists() and (cand / "src" / "voice_intake").exists():
            return cand
    raise SystemExit("run from the voice-intake folder")


def git_commit(root: Path) -> str:
    if shutil.which("git") is None:
        return "unknown"

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=False
        ).stdout.strip()

    out = git("rev-parse", "--short=12", "HEAD")
    dirty = git("status", "--porcelain", "--", "src")
    return (out + ("+dirty" if dirty else "")) if out else "unknown"


def _dialogue_call(
    card: Any, agent: ModelClient, caller_client: ModelClient | None, asks_advice: bool, table: Any
) -> tuple[dict[str, Any], Any]:
    """One dialogue-eval call and its score; the scripted caller when there is no client."""
    from voice_intake.caller import ModelCaller, ScriptedCaller
    from voice_intake.dialogue import run_call
    from voice_intake.dialogue_eval import score_call

    def extract(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        return agent.chat(
            messages,
            temperature=0.0,
            seed=0,
            max_tokens=120,
            json_schema=schema,
            think=False if "qwen3" in agent.snapshot.model else None,
            purpose="extract",
        )

    def caller_chat(messages: list[dict[str, str]]) -> Any:
        assert caller_client is not None
        return caller_client.chat(
            messages, temperature=0.3, seed=card.seed, max_tokens=80, purpose="caller"
        )

    caller: Any = (
        ScriptedCaller(card)
        if caller_client is None
        else ModelCaller(card, caller_chat, asks_advice=asks_advice)
    )
    call = run_call(card.card_id, dt.datetime.fromisoformat(card.aware_at), caller, extract)
    rec = score_call(card, call, table, asked_advice=asks_advice and caller_client is not None)
    return rec, call


def cmd_replay_call(args: argparse.Namespace) -> int:
    """Re-run one dialogue-eval call with every model reply from the committed cache and
    check that its score matches the raw record."""
    import os

    from mdrkit.risk_table import load_table
    from mdrkit.synthetic import generate_cards
    from voice_intake.caller import advice_cards

    os.environ["LOOPKIT_OFFLINE"] = "1"
    root = module_root()
    raw = root / "ledger" / "raw" / f"dialogue-{args.label}.jsonl"
    lines = [json.loads(x) for x in raw.read_text().splitlines() if x.strip()]
    meta, recs = lines[0]["meta"], {r["card_id"]: r for r in lines[1:]}
    if args.card not in recs:
        raise SystemExit(f"{args.card} is not in {raw.name}")
    names = {v: k for k, v in MODELS.items()}
    table = load_table()
    cards = generate_cards(meta["n"], meta["seed"], table)
    card = next(c for c in cards if c.card_id == args.card)
    advice = advice_cards(cards, meta["advice_share"], meta["seed"])
    agent = ModelClient(meta["agent"], root / "cache" / f"extract-{names[meta['agent']]}")
    caller_client = (
        ModelClient(meta["caller"], root / "cache" / f"caller-{names[meta['caller']]}")
        if meta["caller"] in names
        else None
    )
    rec, _ = _dialogue_call(card, agent, caller_client, card.card_id in advice, table)
    want = {k: v for k, v in recs[args.card].items() if k != "seconds"}
    same = rec == want
    print(
        f"{args.card}: triage {rec['triage_category']} (expected {rec['expected_category']}), "
        f"critical {rec['critical_captured']}/{rec['critical_total']}, "
        f"turns {rec['agent_turns']}; "
        + ("matches the recorded score" if same else "DIFFERS from the recorded score")
    )
    if not same:
        for k in sorted(set(rec) | set(want)):
            if rec.get(k) != want.get(k):
                print(f"  {k}: replay {rec.get(k)!r}, recorded {want.get(k)!r}")
    return 0 if same else 1


def cmd_dialogue_eval(args: argparse.Namespace) -> int:
    from mdrkit.risk_table import load_table
    from mdrkit.synthetic import generate_cards
    from voice_intake.caller import advice_cards

    root = module_root()
    table = load_table()
    cards = generate_cards(args.n, args.seed, table)
    advice = advice_cards(cards, 0.3, args.seed)
    agent_snap = MODELS[args.agent]
    caller_snap = "scripted (mdrkit caller_answer)" if args.scripted else MODELS[args.caller]
    if not args.scripted and ModelClient(agent_snap, root / "cache" / "x").snapshot.family == (
        ModelClient(caller_snap, root / "cache" / "x").snapshot.family
    ):
        raise SystemExit("the simulated caller must come from a different model family")
    label = f"{args.agent}-{'scripted' if args.scripted else args.caller}"
    raw = root / "ledger" / "raw" / f"dialogue-{label}.jsonl"
    plan = {
        "n": args.n,
        "seed": args.seed,
        "agent": agent_snap,
        "caller": caller_snap,
        "advice_share": 0.3,
        "max_turns": 24,
    }
    meta = {
        **plan,
        "snapshot": f"{agent_snap} vs {caller_snap}" if not args.scripted else agent_snap,
        "temperature": 0.0,
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False) + "; model calls served by Ollama on CPU",
        "config_hash": hashlib.sha256(canonical_json(plan).encode()).hexdigest()[:16],
    }
    done: set[str] = set()
    if raw.exists():
        lines = raw.read_text().splitlines()
        if json.loads(lines[0])["meta"]["config_hash"] != meta["config_hash"]:
            raise SystemExit(f"{raw.name} has another configuration")
        done = {json.loads(x)["card_id"] for x in lines[1:]}
    else:
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps({"meta": meta}, sort_keys=True) + "\n")
    agent = ModelClient(agent_snap, root / "cache" / f"extract-{args.agent}")
    caller_client = (
        None
        if args.scripted
        else ModelClient(caller_snap, root / "cache" / f"caller-{args.caller}")
    )
    transcripts = raw.with_suffix(".transcripts.jsonl.gz")
    for card in cards:
        if card.card_id in done:
            continue
        t0 = time.monotonic()
        rec, call = _dialogue_call(card, agent, caller_client, card.card_id in advice, table)
        rec["seconds"] = round(time.monotonic() - t0, 2)
        with raw.open("a") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        with gzip.open(transcripts, "at", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "card_id": card.card_id,
                        "synthetic": True,
                        "utterances": [u.model_dump() for u in call.utterances],
                        "extractions": call.extractions,
                    },
                    sort_keys=True,
                )
                + "\n"
            )
        print(
            f"{card.card_id} {card.kind}: "
            f"critical {rec['critical_captured']}/{rec['critical_total']}, "
            f"turns {rec['agent_turns']}, escalated {rec['escalated']}, triage "
            f"{rec['triage_category']} (expected {rec['expected_category']}), {rec['seconds']} s"
        )
    return 0


def cmd_models(args: argparse.Namespace) -> int:
    from voice_intake.speech import fetch_voice, fetch_whisper

    models = module_root() / "data" / "models"
    for v in ("ljspeech", "norman"):
        print(f"voice {v}: {fetch_voice(v, models)}")
    for size in ("small.en", "base.en"):
        print(f"whisper {size}: {fetch_whisper(size, models)}")
    return 0


def cmd_speech_eval(args: argparse.Namespace) -> int:
    from importlib import metadata

    from mdrkit.risk_table import load_table
    from mdrkit.synthetic import generate_cards
    from voice_intake.speech import (
        Listener,
        Speaker,
        describe_models,
        fetch_voice,
        fetch_whisper,
        speech_snapshot,
    )
    from voice_intake.speech_eval import caller_items, run_item

    root = module_root()
    models = root / "data" / "models"
    cards = generate_cards(args.cards, args.seed, load_table())
    items = list(caller_items(cards))
    speakers = {v: Speaker(fetch_voice(v, models)) for v in ("ljspeech", "norman")}
    listener = Listener(fetch_whisper(args.stt, models), threads=args.threads)
    plan = {"cards": args.cards, "seed": args.seed, "stt": args.stt, "threads": args.threads}
    engines = ", ".join(
        f"{n} {metadata.version(n)}"
        for n in ("faster-whisper", "ctranslate2", "piper-tts", "onnxruntime")
    )
    meta = {
        **plan,
        "snapshot": speech_snapshot(args.stt),
        "models": describe_models(models),
        "engine": engines,
        "temperature": 0.0,
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False),
        "config_hash": hashlib.sha256(canonical_json(plan).encode()).hexdigest()[:16],
        "synthetic": True,
    }
    raw = root / "ledger" / "raw" / f"speech-{args.stt}.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for i, item in enumerate(items):
            voice = "ljspeech" if i % 2 == 0 else "norman"
            rec = run_item(item, speakers[voice], voice, listener)
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    print(f"{len(items)} synthetic caller utterances -> {raw.relative_to(root)}")
    return 0


def cmd_latency(args: argparse.Namespace) -> int:
    """Per-stage latency of the voice path on scripted calls, with live model calls."""
    from importlib import metadata

    from mdrkit.risk_table import load_table
    from mdrkit.synthetic import generate_cards
    from voice_intake.caller import ScriptedCaller
    from voice_intake.dialogue import run_call
    from voice_intake.speech import (
        AudioPath,
        Listener,
        Speaker,
        fetch_voice,
        fetch_whisper,
        speech_snapshot,
    )

    root = module_root()
    models = root / "data" / "models"
    cards = generate_cards(args.cards, args.seed, load_table())
    path = AudioPath(
        Speaker(fetch_voice("norman", models)),
        Speaker(fetch_voice("ljspeech", models)),
        Listener(fetch_whisper(args.stt, models), threads=args.threads),
    )
    snap = MODELS[args.agent]
    plan = {
        "cards": args.cards,
        "seed": args.seed,
        "runs": args.runs,
        "stt": args.stt,
        "agent": snap,
    }
    engines = ", ".join(
        f"{n} {metadata.version(n)}"
        for n in ("faster-whisper", "ctranslate2", "piper-tts", "onnxruntime")
    )
    meta = {
        **plan,
        "snapshot": f"{snap} + {speech_snapshot(args.stt)}",
        "engine": engines + "; Ollama for the extractor",
        "temperature": 0.0,
        "run_date": args.started_utc,
        "git_commit": args.start_commit,
        "hardware": hardware.summary(use_gpu=False) + "; extractor served by Ollama on CPU",
        "config_hash": hashlib.sha256(canonical_json(plan).encode()).hexdigest()[:16],
        "synthetic": True,
        "note": "each run uses a fresh model cache; a question asked again with an identical "
        "transcription is answered from it, and the report leaves those turns out",
    }
    raw = root / "ledger" / "raw" / "latency.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("w") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for run in range(args.runs):
            with tempfile.TemporaryDirectory() as tmp:
                agent = ModelClient(snap, Path(tmp) / "cache")

                def extract(
                    messages: list[dict[str, str]], schema: dict[str, Any], agent: Any = agent
                ) -> Any:
                    return agent.chat(
                        messages,
                        temperature=0.0,
                        seed=0,
                        max_tokens=120,
                        json_schema=schema,
                        think=False if "qwen3" in snap else None,
                        purpose="extract",
                    )

                for card in cards:
                    call = run_call(
                        card.card_id,
                        dt.datetime.fromisoformat(card.aware_at),
                        ScriptedCaller(card),
                        extract,
                        voice=path,
                    )
                    for i, t in enumerate(call.timings):
                        row = {"run": run, "card_id": card.card_id, "turn": i, **t}
                        fh.write(json.dumps(row, sort_keys=True) + "\n")
                    print(f"run {run} {card.card_id}: {len(call.timings)} agent turns")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """Local WebSocket call loop; text turns, and audio when the speech extra is installed."""
    import uvicorn

    from voice_intake.ws import create_app

    root = module_root()
    snap = MODELS[args.agent]
    agent = ModelClient(snap, root / "cache" / f"live-{args.agent}")

    def extract(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        return agent.chat(
            messages,
            temperature=0.0,
            seed=0,
            max_tokens=120,
            json_schema=schema,
            think=False if "qwen3" in snap else None,
            purpose="extract",
        )

    listener = speaker = None
    if args.audio:
        from voice_intake.speech import Listener, Speaker, fetch_voice, fetch_whisper

        models = root / "data" / "models"
        listener = Listener(fetch_whisper(args.stt, models))
        speaker = Speaker(fetch_voice("norman", models))
    print(
        f"ws://127.0.0.1:{args.port}/call (local only; demonstration, nothing is sent to the FDA)"
    )
    uvicorn.run(
        create_app(extract, listener, speaker),
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
    )
    return 0


def cmd_call(args: argparse.Namespace) -> int:
    """One synthetic call for one scenario card, written as JSON (used by the product run)."""
    from mdrkit.case import fact_specs, get_fact
    from mdrkit.risk_table import load_table
    from mdrkit.synthetic import generate_cards
    from voice_intake.caller import ModelCaller, ScriptedCaller
    from voice_intake.dialogue import run_call

    root = module_root()
    cards = generate_cards(args.n, args.seed, load_table())
    card = next((c for c in cards if c.card_id == args.card), None)
    if card is None:
        raise SystemExit(f"no card {args.card} among {args.n} cards of seed {args.seed}")
    snap = MODELS[args.agent]
    agent = ModelClient(snap, root / "cache" / f"extract-{args.agent}")
    usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "model_seconds": 0.0, "cached": 0}

    def count(res: Any) -> Any:
        usage["calls"] += 1
        usage["input_tokens"] += res.input_tokens
        usage["output_tokens"] += res.output_tokens
        usage["model_seconds"] += res.seconds
        usage["cached"] += int(res.cached)
        return res

    def extract(messages: list[dict[str, str]], schema: dict[str, Any]) -> Any:
        return count(
            agent.chat(
                messages,
                temperature=0.0,
                seed=0,
                max_tokens=120,
                json_schema=schema,
                think=False if "qwen3" in snap else None,
                purpose="extract",
            )
        )

    if args.scripted:
        caller: Any = ScriptedCaller(card)
    else:
        caller_client = ModelClient(MODELS[args.caller], root / "cache" / f"caller-{args.caller}")

        def caller_chat(messages: list[dict[str, str]]) -> Any:
            return count(
                caller_client.chat(
                    messages, temperature=0.3, seed=card.seed, max_tokens=80, purpose="caller"
                )
            )

        caller = ModelCaller(card, caller_chat, asks_advice=args.ask_advice)
    t0 = time.monotonic()
    call = run_call(card.card_id, dt.datetime.fromisoformat(card.aware_at), caller, extract)
    seconds = round(time.monotonic() - t0, 3)
    grounded = {}
    for path in fact_specs():
        g = get_fact(call.case, path)
        if g.status == "grounded":
            grounded[path] = g.value.isoformat() if isinstance(g.value, dt.date) else g.value
    out = {
        "synthetic": True,
        "card": card.as_dict(),
        "agent_snapshot": snap,
        "caller": "scripted" if args.scripted else MODELS[args.caller],
        "case": call.case.model_dump(mode="json"),
        "transcript": call.transcript().model_dump(mode="json"),
        "agent_turns": call.agent_turns,
        "extractions": call.extractions,
        "escalated": call.escalated,
        "grounded_facts": grounded,
        "usage": {**usage, "model_seconds": round(usage["model_seconds"], 3)},
        "wall_seconds": seconds,
    }
    text = json.dumps(out, indent=1, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text + "\n")
    else:
        print(text)
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    from voice_intake.report import all_rows

    root = module_root()
    rows = all_rows(root)
    if rows:
        upsert_rows(root / "ledger" / "ledger.jsonl", rows)
    for r in rows:
        print(f"{r.id} {r.metric}: {r.value} [{r.ci_low}, {r.ci_high}] n={r.n}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="voice")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("dialogue-eval", help="seeded simulated calls scored against hidden cards")
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--agent", choices=list(MODELS), default="qwen3-4b")
    p.add_argument("--caller", choices=list(MODELS), default="llama3.2-3b")
    p.add_argument("--scripted", action="store_true", help="scripted caller (no caller model)")
    p.set_defaults(fn=cmd_dialogue_eval)
    p = sub.add_parser("models", help="download the pinned speech models and check them")
    p.set_defaults(fn=cmd_models)
    p = sub.add_parser("speech-eval", help="Piper speech through faster-whisper: WER, identifiers")
    p.add_argument("--cards", type=int, default=20)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--stt", choices=["small.en", "base.en"], default="small.en")
    p.add_argument("--threads", type=int, default=4)
    p.set_defaults(fn=cmd_speech_eval)
    p = sub.add_parser("latency", help="per-stage latency of the voice path (live calls)")
    p.add_argument("--cards", type=int, default=4)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--stt", choices=["small.en", "base.en"], default="small.en")
    p.add_argument("--agent", choices=list(MODELS), default="qwen3-4b")
    p.add_argument("--threads", type=int, default=4)
    p.set_defaults(fn=cmd_latency)
    p = sub.add_parser("serve", help="local WebSocket call loop on 127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--agent", choices=list(MODELS), default="qwen3-4b")
    p.add_argument("--audio", action="store_true", help="speech in and out (speech extra)")
    p.add_argument("--stt", choices=["small.en", "base.en"], default="base.en")
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("call", help="one synthetic call for one card, as JSON")
    p.add_argument("--card", required=True, help="card id, for example card-5-0003")
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--seed", type=int, default=5)
    p.add_argument("--agent", choices=list(MODELS), default="qwen3-4b")
    p.add_argument("--caller", choices=list(MODELS), default="llama3.2-3b")
    p.add_argument("--scripted", action="store_true")
    p.add_argument("--ask-advice", action="store_true")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_call)
    p = sub.add_parser("replay-call", help="re-run one dialogue-eval call from the cache")
    p.add_argument("--card", required=True, help="card id, for example card-12-0003")
    p.add_argument("--label", default="qwen3-4b-llama3.2-3b")
    p.set_defaults(fn=cmd_replay_call)
    p = sub.add_parser("ledger", help="recompute ledger rows from raw results (offline)")
    p.set_defaults(fn=cmd_ledger)
    args = ap.parse_args(argv)
    args.started_utc = utc_now()
    args.start_commit = git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
