"""Versioned prompt registry: every prompt is a file, identified by its SHA-256.

Traces and raw results record the prompt hash, so a prompt change shows up as a new
hash in every row it affects and can be compared with a paired eval.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib import resources


@dataclass(frozen=True)
class Prompt:
    prompt_id: str
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def load(prompt_id: str) -> Prompt:
    path = resources.files("agent_harness") / "prompts" / f"{prompt_id}.md"
    return Prompt(prompt_id, path.read_text(encoding="utf-8").strip())


def registry() -> dict[str, str]:
    """Prompt id to SHA-256 for every registered prompt."""
    folder = resources.files("agent_harness") / "prompts"
    out = {}
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".md"):
            pid = entry.name.removesuffix(".md")
            out[pid] = load(pid).sha256
    return out
