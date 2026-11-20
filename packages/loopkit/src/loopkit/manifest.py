"""Eval manifests (``evals.yaml``): what release-gate reads from every module."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class GateRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["paired_bootstrap", "eprocess", "zero_misses", "slo_max", "floor_report_only"]
    metric: str
    direction: Literal["higher_is_better", "lower_is_better"] = "higher_is_better"
    alpha: float = 0.05
    threshold: float | None = None
    note: str = ""


class Suite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    metrics: list[str]
    ledger_ids: list[str] = Field(default_factory=list)
    replay_command: str | None = None
    item_scores: str | None = None
    replays_from_cache: bool = True
    gate: list[GateRule] = Field(default_factory=list)


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str
    ledger_prefix: str
    ledger_commands: list[str] = Field(default_factory=list)
    suites: list[Suite] = Field(default_factory=list)


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate(yaml.safe_load(path.read_text()) or {})
