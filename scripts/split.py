"""Split a module folder into its own history on branch split/<folder>.

`git subtree split` extracts the folder's history unchanged. One extra commit on top
rewrites the uv sources so the core packages install from the umbrella repository at
their release tags, and copies the shared dev tooling configuration, so the branch is
a standalone repository. Pushing the branch is an owner step.

Usage: python scripts/split.py <folder> [--branch NAME]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UMBRELLA_URL = "https://github.com/techshamiks555/voice-to-emdr"
MODULES = [
    "ontology-studio",
    "finetune-eval",
    "agent-harness",
    "enterprise-sandbox",
    "voice-intake",
    "release-gate",
]
# product/ is the umbrella's composition of the six modules: it runs inside the umbrella
# only and is never split (AGENTS.md section 5: split-check covers the six modules).
CORE = {"v2e-loopkit": "loopkit", "v2e-mdrkit": "mdrkit", "v2e-recordkit": "recordkit"}


def git(*args: str, cwd: Path = ROOT, check: bool = True) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=check
    ).stdout.strip()


def core_version(pkg_dir: str) -> str:
    data = tomllib.loads((ROOT / "packages" / pkg_dir / "pyproject.toml").read_text())
    return str(data["project"]["version"])


def core_source(dist: str, mode: str, rev: str | None = None) -> str:
    folder = CORE[dist]
    sub = f"packages/{folder}"
    if mode == "github":
        tag = f"{folder}/v{core_version(folder)}"
        return f'{dist} = {{ git = "{UMBRELLA_URL}", tag = "{tag}", subdirectory = "{sub}" }}'
    return f'{dist} = {{ git = "file://{ROOT}", rev = "{rev}", subdirectory = "{sub}" }}'


# A core package source line in either form: the workspace form in the umbrella, or
# the git form already written on a split branch.
_WS = re.compile(r"^(v2e-(?:loopkit|mdrkit|recordkit))\s*=\s*\{.*\}\s*$", re.M)


def rewrite_pyproject(text: str, mode: str, rev: str | None = None) -> str:
    text = _WS.sub(lambda m: core_source(m.group(1), mode, rev), text)
    root = (ROOT / "pyproject.toml").read_text()
    data = tomllib.loads(text)
    extra = []
    if "dependency-groups" not in data:
        dev = tomllib.loads(root)["dependency-groups"]["dev"]
        extra.append("[dependency-groups]\ndev = [\n" + "".join(f'  "{d}",\n' for d in dev) + "]\n")
    for table in ("tool.ruff", "tool.ruff.lint", "tool.ruff.lint.isort", "tool.pytest.ini_options"):
        head = f"[{table}]"
        if head not in text:
            block = root.split(head, 1)[1].split("\n[", 1)[0]
            extra.append(head + block.rstrip() + "\n")
    return text.rstrip() + "\n\n" + "\n".join(extra) if extra else text


def rewrite_tree(tree: Path, mode: str, rev: str | None = None) -> None:
    pp = tree / "pyproject.toml"
    pp.write_text(rewrite_pyproject(pp.read_text(), mode, rev))


def split(folder: str, branch: str) -> str:
    if folder not in MODULES:
        raise SystemExit(f"unknown module folder: {folder}")
    base = git("subtree", "split", f"--prefix={folder}", "HEAD")
    with tempfile.TemporaryDirectory(prefix=f"split-{folder}-") as tmp:
        wt = Path(tmp) / "wt"
        git("worktree", "add", "--detach", str(wt), base)
        try:
            rewrite_tree(wt, "github")
            git("add", "-A", cwd=wt)
            # A fresh clone may have no committer identity; the split commit is generated
            # by this script, so fall back to a neutral one rather than fail.
            ident = (
                []
                if git("config", "user.name", check=False)
                else [
                    "-c",
                    "user.name=voice-to-emdr split script",
                    "-c",
                    "user.email=split@localhost",
                ]
            )
            git(
                *ident,
                "commit",
                "-q",
                # The umbrella's pre-commit hooks expect the umbrella workspace; this
                # generated commit on the split tree is checked by split-check instead.
                "--no-verify",
                "-m",
                f"chore({folder}): install core packages from umbrella release tags",
                cwd=wt,
            )
            head = git("rev-parse", "HEAD", cwd=wt)
        finally:
            git("worktree", "remove", "--force", str(wt))
    git("branch", "-f", branch, head)
    return head


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--branch")
    args = ap.parse_args()
    branch = args.branch or f"split/{args.folder}"
    head = split(args.folder, branch)
    print(f"{branch} -> {head[:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
