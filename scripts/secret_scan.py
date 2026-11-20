"""Secret scan over the tracked tree and over the full git history.

Combines the detect-secrets pattern plugins with a few explicit token patterns. The two
entropy plugins are left out: the repository is full of SHA-256 content hashes and
checksums, which they flag by design. Findings print the commit, file and line number
only, never the matched value.

Usage: python scripts/secret_scan.py [--tree] [--history]
Exit status is 1 when anything is found.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from detect_secrets.core.plugins.util import get_mapping_from_secret_type_to_class
from detect_secrets.plugins.base import BasePlugin
from detect_secrets.settings import default_settings

PATTERNS = {
    "aws-access-key": re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "private-key": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY"),
    "github-token": re.compile(
        r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|github_pat_[A-Za-z0-9_]{60,}"
    ),
    "huggingface-token": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "openai-style-key": re.compile(r"\bsk-(proj-)?[A-Za-z0-9_\-]{32,}\b"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
}

# Files whose content is binary or generated and cannot hold a hand-typed secret.
SKIP_SUFFIXES = {".gz", ".png", ".jpg", ".wav", ".mp3", ".ogg", ".cast", ".lock", ".svg"}
ALLOWLIST_FILE = Path(".secrets-allowlist")


@dataclass(frozen=True)
class Finding:
    where: str
    path: str
    line_no: int
    kind: str
    fingerprint: str

    def render(self) -> str:
        loc = f"{self.where}:{self.path}:{self.line_no}"
        return f"{loc}: {self.kind} (fingerprint {self.fingerprint})"


def _fingerprint(path: str, line: str) -> str:
    return hashlib.sha256(f"{path}\0{line.strip()}".encode()).hexdigest()[:16]


def _allowlist() -> set[str]:
    if not ALLOWLIST_FILE.exists():
        return set()
    return {
        ln.split("#", 1)[0].strip()
        for ln in ALLOWLIST_FILE.read_text().splitlines()
        if ln.split("#", 1)[0].strip()
    }


def _plugins() -> list[BasePlugin]:
    return [
        cls()
        for cls in get_mapping_from_secret_type_to_class().values()
        if "Entropy" not in cls.__name__
    ]


def scan_text_line(plugins: list[BasePlugin], path: str, line: str, no: int) -> list[str]:
    kinds = [name for name, rx in PATTERNS.items() if rx.search(line)]
    if len(line) < 4000:
        found = {
            s.type
            for p in plugins
            for s in p.analyze_line(filename=path, line=line, line_number=no)
        }
        kinds.extend(sorted(found))
    return kinds


def _skip(path: str) -> bool:
    return Path(path).suffix in SKIP_SUFFIXES


def scan_tree(plugins: list[BasePlugin]) -> Iterator[Finding]:
    files = (
        subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True)
        .stdout.decode()
        .split("\0")
    )
    for path in filter(None, files):
        if _skip(path) or not Path(path).is_file():
            continue
        try:
            text = Path(path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for no, line in enumerate(text.splitlines(), 1):
            for kind in scan_text_line(plugins, path, line, no):
                yield Finding("tree", path, no, kind, _fingerprint(path, line))


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def scan_history(plugins: list[BasePlugin]) -> Iterator[Finding]:
    proc = subprocess.Popen(
        ["git", "log", "--all", "-p", "--no-color", "--unified=0", "--format=COMMIT %H"],
        stdout=subprocess.PIPE,
    )
    assert proc.stdout is not None
    commit, path, line_no = "", "", 0
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip("\n")
        if line.startswith("COMMIT "):
            commit = line[7:19]
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else line[4:]
        elif m := _HUNK.match(line):
            line_no = int(m.group(1))
        elif line.startswith("+") and not line.startswith("+++"):
            if not _skip(path):
                for kind in scan_text_line(plugins, path, line[1:], line_no):
                    yield Finding(commit, path, line_no, kind, _fingerprint(path, line[1:]))
            line_no += 1
    proc.wait()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", action="store_true")
    ap.add_argument("--history", action="store_true")
    args = ap.parse_args()
    if not (args.tree or args.history):
        args.tree = args.history = True
    allow = _allowlist()
    found: list[Finding] = []
    with default_settings():
        plugins = _plugins()
        if args.tree:
            found += [f for f in scan_tree(plugins) if f.fingerprint not in allow]
        if args.history:
            found += [f for f in scan_history(plugins) if f.fingerprint not in allow]
    for f in found:
        print(f.render())
    scopes = " and ".join(s for s, on in (("tree", args.tree), ("history", args.history)) if on)
    print(f"secret scan ({scopes}): {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
