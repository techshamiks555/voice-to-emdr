"""`onto`: build, check, edit, review, search and serve the ontology."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from loopkit.client import ModelClient
from loopkit.ledger import utc_now
from ontology_studio import bench, corpus
from ontology_studio.changes import load_request
from ontology_studio.release import diff, release_notes
from ontology_studio.search import STRATEGIES, build_index, index_docs_path, search
from ontology_studio.studio import Studio

# Pinned local models (Ollama manifest digests checked 2026-11-20). The embedding model
# and the strategy chooser are both local; the chooser only picks a strategy.
EMBED_SNAPSHOT = (
    "ollama/nomic-embed-text:latest@sha256:"
    "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f#F16"
)
CHOOSER_SNAPSHOT = (
    "ollama/llama3.2:3b@sha256:"
    "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72#Q4_K_M"
)


def _studio(args: argparse.Namespace) -> Studio:
    return Studio.locate(args.root)


def _clients(st: Studio) -> tuple[ModelClient, ModelClient]:
    cache = st.root / "cache"
    embed = ModelClient(EMBED_SNAPSHOT, cache / "embeddings")
    chooser = ModelClient(CHOOSER_SNAPSHOT, cache / "chooser", store_messages=False)
    return embed, chooser


def cmd_fetch(args: argparse.Namespace) -> int:
    print(_studio(args).fetch())
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    st = _studio(args)
    t0 = time.perf_counter()
    version = st.init()
    entry = st.releases.index()["releases"][version]
    print(f"current release {version}: {entry['release_hash']} ({time.perf_counter() - t0:.1f} s)")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    st = _studio(args)
    ok, rebuilt, expected = st.check(args.version)
    print(f"{'reproduced' if ok else 'MISMATCH'}: rebuilt {rebuilt}, index {expected}")
    return 0 if ok else 1


def cmd_validate(args: argparse.Namespace) -> int:
    st = _studio(args)
    v = st.validate(load_request(Path(args.request).read_text()))
    print(json.dumps(v.summary(), indent=2, default=list))
    return 0 if v.passed else 1


def _records() -> Any:
    from recordkit.db import connect, use_app_role
    from recordkit.records import Records

    if not os.environ.get("RECORDKIT_DSN"):
        raise SystemExit("set RECORDKIT_DSN to a migrated records database to review changes")
    conn = connect(autocommit=False)
    use_app_role(conn)
    return conn, Records(conn)


def cmd_propose(args: argparse.Namespace) -> int:
    from ontology_studio import review

    st = _studio(args)
    v = st.validate(load_request(Path(args.request).read_text()))
    conn, records = _records()
    with conn:
        rid = review.submit(records, v)
    print(
        f"submitted {v.cr.cr_id} as record {rid} (gates passed: {v.passed}; "
        f"approvals required: {2 if v.breaking else 1})"
    )
    return 0


def _reviewers(st: Studio) -> Any:
    from ontology_studio.review import Reviewers

    return Reviewers(st.root / ".runtime" / "reviewers.json")


def cmd_reviewer_add(args: argparse.Namespace) -> int:
    st = _studio(args)
    phrase = getpass.getpass("New passphrase: ")
    _reviewers(st).add(args.actor_id, args.display_name, phrase)
    print(f"reviewer {args.actor_id} added (hash stored in .runtime, not committed)")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    from ontology_studio import review

    st = _studio(args)
    phrase = getpass.getpass(f"Passphrase for {args.actor_id} (re-authentication): ")
    conn, records = _records()
    with conn:
        review.approve(records, _reviewers(st), uuid.UUID(args.record_id), args.actor_id, phrase)
    print("signed (approval)")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    from ontology_studio import review

    st = _studio(args)
    conn, records = _records()
    with conn:
        version = review.apply(st, records, uuid.UUID(args.record_id), args.actor_id)
    print(f"published release {version}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    st = _studio(args)
    d = diff(st.store_for(args.old), st.store_for(args.new))
    print(release_notes(args.new, args.old, d, []))
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    st = _studio(args)
    st.releases.rollback(args.version)
    print(f"current release is now {args.version} (recorded in releases/index.json history)")
    return 0


def cmd_lookup(args: argparse.Namespace) -> int:
    st = _studio(args)
    version = st.current or st.init()
    store = st.store_for(version)
    from ontology_studio.search import concept_rows

    rows = concept_rows(store)
    term = args.term.strip()
    hits = [(c, r) for c, r in rows.items() if c == term.upper()] or [
        (c, r)
        for c, r in rows.items()
        if any(
            term.lower() in lab.lower() for lab in r.get("prefLabel", []) + r.get("altLabel", [])
        )
    ]
    for code, r in sorted(hits)[: args.limit]:
        print(
            json.dumps(
                {
                    "code": code,
                    "ontology_version": version,
                    "pref_label": r.get("prefLabel"),
                    "alt_labels": r.get("altLabel", []),
                    "broader": r.get("broader", []),
                }
            )
        )
    return 0 if hits else 1


def cmd_sparql(args: argparse.Namespace) -> int:
    st = _studio(args)
    store = st.store_for(st.current or st.init())
    res = store.query(args.query, use_default_graph_as_union=True)
    for sol in res:  # type: ignore[union-attr]
        print(
            json.dumps(
                {
                    str(v.value): (sol[v].value if sol[v] is not None else None)
                    for v in res.variables
                }
            )
        )  # type: ignore[union-attr]
    return 0


def _index(st: Studio, embed: ModelClient | None) -> Any:
    version = st.current or st.init()
    paragraphs = corpus.load(st.root / "corpus" / "ecfr-part803.jsonl")
    fn = (lambda texts: embed.embed(texts, purpose="index", dtype="float16")) if embed else None
    index = build_index(st.store_for(version), paragraphs, version, fn)
    index.save_docs(index_docs_path(st.root, version))
    return index


def cmd_search(args: argparse.Namespace) -> int:
    st = _studio(args)
    embed, chooser = _clients(st)
    index = _index(st, embed)
    qvec = (
        None
        if args.strategy == "keyword"
        else embed.embed(["search_query: " + args.query], dtype="float16")[0]
    )
    res = search(
        index,
        args.query,
        args.strategy,
        k=args.k,
        qvec=qvec,
        chat=lambda m: chooser.chat(m, max_tokens=8, purpose="choose strategy").text,
    )
    print(
        json.dumps(
            {
                "ontology_version": res.ontology_version,
                "strategy": res.strategy,
                "chosen": res.chosen,
                "hits": [h.__dict__ for h in res.hits],
            },
            indent=2,
        )
    )
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    st = _studio(args)
    embed, chooser = _clients(st)
    index = _index(st, embed)
    version = index.version
    questions = bench.make_questions(
        st.store_for(version),
        corpus.load(st.root / "corpus" / "ecfr-part803.jsonl"),
        n_per_type=args.n,
    )
    config = {
        "n_per_type": args.n,
        "k": 10,
        "runs": args.runs,
        "strategies": list(STRATEGIES),
        "ontology_version": version,
        "release_hash": st.releases.index()["releases"][version]["release_hash"],
    }
    meta = bench.bench_meta(
        f"{EMBED_SNAPSHOT} + {CHOOSER_SNAPSHOT}",
        config,
        st.root,
        args.run_date or args.started_utc,
        commit=args.start_commit,
    )
    committed = st.root / "ledger" / "raw" / f"search-{version}.jsonl"
    raw = Path(args.out) if args.out else committed
    t0 = time.perf_counter()
    bench.run_benchmark(
        index,
        questions,
        lambda text: embed.embed([text], purpose="query", dtype="float16")[0],
        lambda m: chooser.chat(m, max_tokens=8, purpose="choose strategy").text,
        raw,
        meta,
        runs=args.runs,
    )
    print(
        f"{len(questions)} questions x {len(STRATEGIES)} strategies x {args.runs} runs -> "
        f"{raw} ({time.perf_counter() - t0:.1f} s)"
    )
    if raw != committed and committed.exists():
        summary = bench.compare_runs(committed, raw)
        print(json.dumps(summary, indent=2))
        return 0 if summary["identical_share"] == 1.0 else 1
    return 0


def cmd_suggest(args: argparse.Namespace) -> int:
    from ontology_studio.suggest import suggest

    st = _studio(args)
    embed, _ = _clients(st)
    index = _index(st, embed)
    qvec = embed.embed(["search_query: " + args.narrative], dtype="float16")[0]
    print(
        json.dumps(
            {
                "ontology_version": index.version,
                "codes": suggest(index, args.narrative, args.strategy, qvec=qvec, k=args.k),
            }
        )
    )
    return 0


def cmd_suggest_batch(args: argparse.Namespace) -> int:
    """Export ranked candidate codes for sampled reports: a pinned artifact for finetune-eval."""
    from ontology_studio import suggest

    st = _studio(args)
    embed, _ = _clients(st)
    index = _index(st, embed)
    release = st.releases.index()["releases"][index.version]["release_hash"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with out.open("w") as fh:
        for data in args.data:
            reports = suggest.silver_reports(
                Path(data), st.store_for(index.version), args.n, seed=args.seed
            )
            for rep in reports:
                qvec = embed.embed(
                    ["search_query: " + rep["narrative"]], purpose="narrative", dtype="float16"
                )[0]
                codes = suggest.suggest(index, rep["narrative"], "hybrid", qvec=qvec, k=args.k)
                fh.write(
                    json.dumps(
                        {
                            "report_number": rep["report_number"],
                            "source": Path(data).name,
                            "gold": rep["gold"],
                            "candidates": codes,
                            "strategy": "hybrid",
                            "ontology_version": index.version,
                            "release_hash": release,
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )
                n += 1
    print(f"{n} reports -> {out}")
    return 0


def cmd_suggest_eval(args: argparse.Namespace) -> int:
    from ontology_studio import suggest

    st = _studio(args)
    embed, _ = _clients(st)
    index = _index(st, embed)
    reports = suggest.silver_reports(Path(args.data), st.store_for(index.version), args.n)
    config = {
        "n": args.n,
        "seed": suggest.SEED,
        "data": Path(args.data).name,
        "ontology_version": index.version,
        "narrative_chars": 1500,
    }
    meta = bench.bench_meta(
        EMBED_SNAPSHOT, config, st.root, args.run_date or args.started_utc, commit=args.start_commit
    )
    raw = st.root / "ledger" / "raw" / f"suggest-{index.version}.jsonl"
    suggest.run_eval(
        index,
        reports,
        lambda text: embed.embed([text], purpose="narrative", dtype="float16")[0],
        raw,
        meta,
    )
    print(f"{len(reports)} reports -> {raw}")
    return 0


def cmd_demo_review(args: argparse.Namespace) -> int:
    """Scripted review in a throwaway database and a scratch copy of the module.

    The reviewer is a fixture account labelled as scripted; nothing here touches the
    committed releases.
    """
    import shutil
    import tempfile

    import psycopg

    from ontology_studio import review
    from ontology_studio.changes import ChangeRequest
    from recordkit.db import connect, migrate, use_app_role
    from recordkit.records import Records
    from recordkit.testing import throwaway_postgres

    st = _studio(args)
    with tempfile.TemporaryDirectory() as tmp, throwaway_postgres() as dsn:
        scratch = Path(tmp) / "ontology-studio"
        shutil.copytree(
            st.root, scratch, ignore=shutil.ignore_patterns(".runtime", "cache", "ledger")
        )
        demo = Studio(scratch)
        with connect(dsn) as conn:
            migrate(conn)
        conn = connect(dsn, autocommit=True)
        use_app_role(conn)
        records = Records(conn)
        reviewers = review.Reviewers(Path(tmp) / "reviewers.json")
        phrase = "scripted fixture passphrase"
        reviewers.add(
            "human:reviewer-scripted", "Scripted Reviewer (fixture)", phrase, scripted=True
        )
        cr = ChangeRequest.model_validate_json(Path(args.request).read_text())
        v = demo.validate(cr)
        rid = review.submit(records, v)
        print(
            f"submitted {cr.cr_id} by {cr.author_type} {cr.author_id}: gates passed={v.passed}, "
            f"next version {v.next_version}"
        )
        try:
            review.apply(demo, records, rid, "human:reviewer-scripted")
        except psycopg.Error as exc:
            print(f"apply before signature refused by the database: {str(exc).splitlines()[0]}")
        else:
            raise RuntimeError("apply succeeded without a human signature")
        review.approve(records, reviewers, rid, "human:reviewer-scripted", phrase)
        print("scripted fixture reviewer re-authenticated and signed (approval)")
        version = review.apply(demo, records, rid, "human:reviewer-scripted")
        print(f"published release {version} in the scratch copy")
        for e in records.audit_trail(rid):
            print(f"  audit #{e['seq']} {e['actor_type']:6} {e['action']:8} {e['actor_id']}")
        conn.close()
    return 0


ENRICH_SNAPSHOT = (
    "ollama/qwen3:8b@sha256:500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41#Q4_K_M"
)


def cmd_enrich_eval(args: argparse.Namespace) -> int:
    from ontology_studio import enrich
    from ontology_studio.service import Service

    st = _studio(args)
    version = st.current or st.init()
    store = st.store_for(version)
    client = ModelClient(ENRICH_SNAPSHOT, st.root / "cache" / "enrich")
    held = enrich.holdout(store, args.frac)
    narratives = enrich.narrative_index(Path(args.narratives))
    config = {
        "frac": args.frac,
        "seed": enrich.SEED,
        "ontology_version": version,
        "narratives": Path(args.narratives).name,
    }
    meta = bench.bench_meta(
        ENRICH_SNAPSHOT,
        config,
        st.root,
        args.run_date or args.started_utc,
        commit=args.start_commit,
    )
    service = Service(st)
    raw = st.root / "ledger" / "raw" / f"enrich-{version}.jsonl"
    res = enrich.run(
        store,
        held,
        lambda m: client.chat(
            m, json_schema=enrich.SCHEMA, think=False, max_tokens=200, purpose="enrichment"
        ),
        narratives,
        ENRICH_SNAPSHOT,
        version,
        raw,
        meta,
        file_request=service.propose,
    )
    filed = sum(1 for r in res if r["status"] != "no proposal")
    print(f"{len(res)} held-out concepts, {filed} change requests filed (awaiting review) -> {raw}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from ontology_studio import evals

    st = _studio(args)
    version = st.current or st.init()
    config = {
        "seed": evals.SEED,
        "ontology_version": version,
        "release_hash": st.releases.index()["releases"][version]["release_hash"],
    }
    meta = bench.bench_meta(
        "n/a (deterministic code)",
        config,
        st.root,
        args.run_date or args.started_utc,
        commit=args.start_commit,
    )
    raw = st.root / "ledger" / "raw"
    t0 = time.perf_counter()
    g = (
        evals.run_gate_eval(st, raw / f"gates-{version}.jsonl", meta)
        if "gates" in args.only
        else []
    )
    i = (
        evals.run_impact_eval(st, raw / f"impact-{version}.jsonl", meta)
        if "impact" in args.only
        else []
    )
    r = (
        evals.run_repro_eval(st, raw / f"repro-{version}.jsonl", meta)
        if "repro" in args.only
        else []
    )
    print(
        f"gate cases {len(g)}, impact cases {len(i)}, rebuilds {len(r)} "
        f"({time.perf_counter() - t0:.1f} s)"
    )
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    from ontology_studio import evals

    st = _studio(args)
    total = 0
    for version in st.releases.index()["releases"]:
        total += len(evals.write_ledger(st.root, version))
    for raw in sorted((st.root / "ledger" / "raw").glob("search-*.jsonl")):
        total += len(bench.write_ledger(raw, st.root))
    from ontology_studio import suggest

    for raw in sorted((st.root / "ledger" / "raw").glob("suggest-*.jsonl")):
        total += len(suggest.write_ledger(raw, st.root))
    from ontology_studio import enrich

    for raw in sorted((st.root / "ledger" / "raw").glob("enrich-*.jsonl")):
        total += len(enrich.write_ledger(raw, st.root))
    print(f"{total} search ledger rows written")
    return 0


def cmd_corpus(args: argparse.Namespace) -> int:
    st = _studio(args)
    n = corpus.fetch(st.root / "corpus" / "ecfr-part803.jsonl")
    print(f"{n} paragraphs")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="onto")
    ap.add_argument("--root", help="ontology-studio folder (default: current directory)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn: Any, help_: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        return p

    add("fetch", cmd_fetch, "download the pinned terminology file and check its checksum")
    add("build", cmd_build, "build the first release from pinned sources (once) and report it")
    p = add(
        "check", cmd_check, "rebuild a release from sources and its change chain; compare hashes"
    )
    p.add_argument("--version")
    p = add("validate", cmd_validate, "run gates, impact analysis and diff on a change request")
    p.add_argument("request")
    p = add("propose", cmd_propose, "submit a change request for human review (recordkit)")
    p.add_argument("request")
    p = add("reviewer-add", cmd_reviewer_add, "create a local reviewer passphrase")
    p.add_argument("actor_id")
    p.add_argument("display_name")
    p = add("approve", cmd_approve, "sign a change request after re-authenticating")
    p.add_argument("record_id")
    p.add_argument("actor_id")
    p = add("apply", cmd_apply, "publish an approved change request as a new release")
    p.add_argument("record_id")
    p.add_argument("actor_id")
    p = add("diff", cmd_diff, "concept-level diff between two releases")
    p.add_argument("old")
    p.add_argument("new")
    p = add("rollback", cmd_rollback, "make an earlier release current again")
    p.add_argument("version")
    p = add("lookup", cmd_lookup, "look up a code or a label")
    p.add_argument("term")
    p.add_argument("--limit", type=int, default=10)
    p = add("sparql", cmd_sparql, "run a SPARQL query over the current release")
    p.add_argument("query")
    p = add("search", cmd_search, "search concepts and regulation paragraphs")
    p.add_argument("query")
    p.add_argument("--strategy", choices=STRATEGIES, default="hybrid")
    p.add_argument("-k", type=int, default=10)
    p = add("bench", cmd_bench, "run the search benchmark (cached model calls)")
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--run-date")
    p.add_argument("--out", help="write raw results here and compare with the committed run")
    p = add("demo-review", cmd_demo_review, "scripted signed review in a throwaway database")
    p.add_argument("request")
    p = add("suggest", cmd_suggest, "suggest IMDRF device-problem codes for a narrative")
    p.add_argument("narrative")
    p.add_argument("--strategy", choices=["keyword", "vector", "hybrid"], default="hybrid")
    p.add_argument("-k", type=int, default=5)
    p = add("suggest-batch", cmd_suggest_batch, "export candidate codes for sampled reports")
    p.add_argument("--data", nargs="+", required=True)
    p.add_argument("--n", type=int, default=300)
    p.add_argument("--seed", type=int, default=20261120)
    p.add_argument("--k", type=int, default=20)
    p.add_argument("--out", required=True)
    p = add("suggest-eval", cmd_suggest_eval, "evaluate code suggestion on openFDA silver labels")
    p.add_argument("--data", default="../data/processed/device-event-2025q1-p8.jsonl.gz")
    p.add_argument("--n", type=int, default=300)
    p.add_argument("--run-date")
    p = add("enrich-eval", cmd_enrich_eval, "run the enrichment agent on held-out synonyms")
    p.add_argument("--frac", type=float, default=0.1)
    p.add_argument("--narratives", default="../data/processed/device-event-2023q2-p7.jsonl.gz")
    p.add_argument("--run-date")
    p = add("eval", cmd_eval, "run the gate, impact and reproducibility evals on the release")
    p.add_argument("--run-date")
    p.add_argument(
        "--only",
        nargs="+",
        default=["gates", "impact", "repro"],
        choices=["gates", "impact", "repro"],
    )
    add("ledger", cmd_ledger, "recompute ledger rows from raw benchmark results (offline)")
    add("corpus", cmd_corpus, "refresh the Part 803 paragraph corpus from eCFR")
    args = ap.parse_args(argv)
    # Run metadata is captured when the process starts, so a long run records the code
    # and the time it actually started from, not those of a later commit.
    args.started_utc = utc_now()
    args.start_commit = bench.git_commit(Path.cwd())
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
