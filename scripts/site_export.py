"""Write site-export/: one folder per module with its project card and page content.

Reads each module's project.json and docs/page.md, checks that the page blocks appear
in the fixed order (Status, Claim, Demo, Run it, How it works, Evals serving and agents,
Built on, Evidence ledger, What went wrong, Skills shown, Links; absent blocks are
skipped, never mocked), and writes site-export/<module>/{project.json,page.md} plus an
index. The output is deterministic so a rerun produces no diff.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = [
    "ontology-studio",
    "finetune-eval",
    "agent-harness",
    "enterprise-sandbox",
    "voice-intake",
    "release-gate",
    "product",
]
ORDER = [
    "Status",
    "Claim",
    "Demo",
    "Run it",
    "How it works",
    "Evals, serving and agents",
    "Built on",
    "Evidence ledger",
    "What went wrong",
    "Skills shown",
    "Links",
]
REQUIRED_KEYS = {"id", "name", "status", "last_updated", "claim", "ledger_ids", "links"}
LABELS = {"Runnable", "Demo on bundled data", "Design (not built)"}


def check_page(text: str) -> list[str]:
    heads = re.findall(r"^## (.+)$", text, re.M)
    problems = [f"unknown block {h!r}" for h in heads if h not in ORDER]
    positions = [ORDER.index(h) for h in heads if h in ORDER]
    if positions != sorted(positions):
        problems.append(f"blocks out of order: {heads}")
    return problems


def main() -> int:
    out = ROOT / "site-export"
    index = []
    problems = []
    for m in MODULES:
        pj = json.loads((ROOT / m / "project.json").read_text())
        missing = REQUIRED_KEYS - set(pj)
        if missing:
            problems.append(f"{m}/project.json missing {sorted(missing)}")
        if pj.get("status") not in LABELS:
            problems.append(f"{m}: status {pj.get('status')!r} is not one of the three labels")
        page = (ROOT / m / "docs" / "page.md").read_text()
        problems += [f"{m}/docs/page.md: {p}" for p in check_page(page)]
        target = out / m
        target.mkdir(parents=True, exist_ok=True)
        (target / "project.json").write_text(json.dumps(pj, indent=2, sort_keys=True) + "\n")
        (target / "page.md").write_text(page)
        index.append({k: pj.get(k) for k in ("id", "name", "status", "last_updated", "claim")})
    (out / "index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    for p in problems:
        print(p)
    print(f"site-export: {len(MODULES)} modules, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
