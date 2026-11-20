"""recordkit command line: migrate and audit-verify."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from recordkit.artifacts import ArtifactStore
from recordkit.db import connect, migrate, use_app_role
from recordkit.records import Records
from recordkit.testing import throwaway_postgres
from recordkit.verify import verify


def sample_flow(dsn: str, store_root: Path) -> None:
    """A scripted record lifecycle with fixture accounts labelled as scripted."""
    with connect(dsn) as conn:
        migrate(conn)
        use_app_role(conn)
        rec = Records(conn)
        rec.ensure_actor("system:intake", "system", "Intake pipeline")
        rec.ensure_actor(
            "ai:extractor",
            "ai",
            "Extraction model",
            model_snapshot_id="ollama/fixture@sha256:" + "0" * 64 + "#none",
        )
        rec.ensure_actor(
            "human:reviewer-scripted", "human", "Scripted Reviewer (fixture)", scripted=True
        )
        rid = rec.create_record(
            "case",
            "system:intake",
            synthetic=True,
            aware_at=dt.datetime(2026, 11, 20, tzinfo=dt.UTC),
        )
        rec.add_version(
            rid,
            {"case_id": str(rid), "synthetic": True, "lot": None},
            "ai:extractor",
            prompt_sha256="1" * 64,
        )
        rec.audit(
            rid,
            "ai:extractor",
            "extract",
            field_path="device.lot_number",
            new_value="L12345",
            prompt_sha256="1" * 64,
        )
        v2 = rec.add_version(
            rid,
            {"case_id": str(rid), "synthetic": True, "lot": "L12345"},
            "human:reviewer-scripted",
            reason="confirmed against audio",
        )
        rec.sign(
            rid,
            v2.version,
            "human:reviewer-scripted",
            "Scripted Reviewer (fixture)",
            "approval",
            auth_method="scripted fixture (re-authenticated)",
        )
        sha = ArtifactStore(store_root).put(b"<emdr synthetic='true'/>")
        rec.register_artifact(sha, "emdr_xml", ArtifactStore(store_root).uri(sha), 24)
        rec.export(rid, sha, "human:reviewer-scripted", "local eMDR mock")
        conn.commit()


def cmd_migrate(args: argparse.Namespace) -> int:
    with connect(args.dsn) as conn:
        print("applied:", migrate(conn) or "nothing new")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    def run(dsn: str) -> int:
        with connect(dsn) as conn:
            rep = verify(conn)
        print(
            f"audit-verify: {rep.records} records, {rep.events} audit events, "
            f"{rep.versions} versions, {rep.signatures} signatures, "
            f"{len(rep.problems)} problem(s)"
        )
        for p in rep.problems:
            print("  " + p)
        return 0 if rep.ok else 1

    if args.dsn or not args.demo:
        return run(args.dsn)
    with throwaway_postgres() as dsn:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            sample_flow(dsn, Path(tmp))
            print("throwaway database populated by the scripted sample flow")
            return run(dsn)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="recordkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("migrate")
    p.add_argument("--dsn")
    p.set_defaults(fn=cmd_migrate)
    p = sub.add_parser("audit-verify", help="recompute hash chains and check signatures")
    p.add_argument("--dsn", help="defaults to RECORDKIT_DSN")
    p.add_argument(
        "--demo",
        action="store_true",
        help="without a DSN, verify a throwaway database from the scripted flow",
    )
    p.set_defaults(fn=cmd_verify)
    args = ap.parse_args(argv)
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
