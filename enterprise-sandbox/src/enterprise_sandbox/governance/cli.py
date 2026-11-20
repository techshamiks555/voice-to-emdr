"""`aims check`: verify governance evidence and write the SoA draft and evidence index."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from enterprise_sandbox.governance.aims import check, write_reports


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aims")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser(
        "check", help="check governance evidence (aligned with ISO/IEC 42001, self-assessed)"
    )
    p.add_argument("--root", default=".")
    p.add_argument("--no-write", action="store_true", help="do not write soa.md and the index")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    res = check(root)
    for w in res.warnings:
        print(f"warning: {w}")
    for e in res.errors:
        print(f"error: {e}")
    if not args.no_write:
        write_reports(root, res)
    print(
        f"aims check: {len(res.errors)} error(s), {len(res.warnings)} warning(s), "
        f"{len(res.evidence)} evidence references"
    )
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
