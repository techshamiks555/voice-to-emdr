"""Shared settings for the training scripts (run on a CUDA machine; see README.md)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"  # Apache-2.0 (model card checked 2026-11-21)
BASE_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"
SMOKE_MODEL = "HuggingFaceTB/SmolLM2-135M-Instruct"  # Apache-2.0; CPU smoke tests only
SEED = 20261120
DATA = Path(__file__).resolve().parent.parent / "data" / "train"
OUT = Path(
    os.environ.get("FE_TRAIN_OUT", Path(__file__).resolve().parent.parent / ".runtime" / "train")
)


def config_hash(cfg: dict) -> str:
    return (
        "sha256:"
        + hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()
    )


def adapter_digest(folder: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(folder.glob("adapter_model*.safetensors")):
        h.update(f.read_bytes())
    return "sha256:" + h.hexdigest()


def write_run_card(folder: Path, cfg: dict) -> None:
    """Record what a reported number needs: base revision, adapter digest, config hash."""
    card = {
        "base_model": cfg.get("model"),
        "base_revision": cfg.get("revision"),
        "config_hash": config_hash(cfg),
        "adapter_sha256": adapter_digest(folder),
        "config": cfg,
    }
    (folder / "run_card.json").write_text(json.dumps(card, indent=2, default=str))
