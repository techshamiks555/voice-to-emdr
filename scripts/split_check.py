"""Prove that each module stands alone.

For each module: split it with scripts/split.py onto a temporary branch, clone that
branch into a temporary directory, point the core packages at this local clone at the
current commit (local-only build; the split branches themselves keep the GitHub tag
URLs), install it alone with uv, run its lint and tests, then run the README quickstart
block literally and time it.

Usage: python scripts/split_check.py [folder ...]
Writes .runtime/split-check/<folder>.json and exits 1 if any module fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import split as splitter

ROOT = splitter.ROOT
OUT = ROOT / ".runtime" / "split-check"
QUICKSTART = re.compile(
    r"<!-- quickstart:start -->\s*```(?:bash|sh)\n(.*?)```\s*<!-- quickstart:end -->", re.S
)


def run(
    cmd: list[str], cwd: Path, timeout: int = 1800, env: dict[str, str] | None = None
) -> tuple[int, str, float]:
    t0 = time.monotonic()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    return p.returncode, (p.stdout + p.stderr)[-4000:], time.monotonic() - t0


def check(folder: str) -> dict[str, object]:
    rev = splitter.git("rev-parse", "HEAD")
    branch = f"split-check/{folder}"
    head = splitter.split(folder, branch)
    result: dict[str, object] = {"module": folder, "umbrella_commit": rev, "split_commit": head}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("VIRTUAL_ENV", "UV_"))}
    try:
        with tempfile.TemporaryDirectory(prefix=f"splitcheck-{folder}-") as tmp:
            clone = Path(tmp) / folder
            splitter.git(
                "clone",
                "-q",
                "--no-local",
                "--single-branch",
                "--branch",
                branch,
                str(ROOT),
                str(clone),
            )
            splitter.rewrite_tree(clone, "local", rev)
            steps: list[tuple[str, list[str]]] = [
                ("install", ["uv", "sync", "--all-extras"]),
                ("lint", ["uv", "run", "ruff", "check", "."]),
                ("tests", ["uv", "run", "pytest", "tests"]),
            ]
            for name, cmd in steps:
                code, tail, secs = run(cmd, clone, env=env)
                ok = code == 0 or (name == "tests" and code == 5)
                result[name] = {
                    "ok": ok,
                    "seconds": round(secs, 1),
                    "note": "no tests collected" if code == 5 else "",
                }
                if not ok:
                    result[name]["tail"] = tail  # type: ignore[index]
                    result["ok"] = False
                    return result
            readme = (clone / "README.md").read_text()
            m = QUICKSTART.search(readme)
            if m is None:
                result["quickstart"] = {"ok": None, "note": "no quickstart block yet"}
            else:
                code, tail, secs = run(
                    ["bash", "-euo", "pipefail", "-c", m.group(1)], clone, timeout=900, env=env
                )
                result["quickstart"] = {
                    "ok": code == 0,
                    "seconds": round(secs, 1),
                    "under_five_minutes": secs < 300,
                }
                if code != 0:
                    result["quickstart"]["tail"] = tail  # type: ignore[index]
                    result["ok"] = False
                    return result
            result["ok"] = True
            return result
    finally:
        splitter.git("branch", "-D", branch)


def main() -> int:
    folders = sys.argv[1:] or splitter.MODULES
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for folder in folders:
        res = check(folder)
        (OUT / f"{folder}.json").write_text(json.dumps(res, indent=2) + "\n")
        qs = res.get("quickstart")
        detail = (qs.get("note") or qs.get("seconds")) if isinstance(qs, dict) else "-"
        print(f"{folder}: {'ok' if res['ok'] else 'FAILED'} (quickstart: {detail})")
        if not res["ok"]:
            failed.append(folder)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
