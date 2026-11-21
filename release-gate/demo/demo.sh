#!/usr/bin/env bash
# Release Gate demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Every command runs for real from the release-gate folder; no model, database or network.
set -euo pipefail
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen gate replay cases/demo-clean
run uv run --frozen gate replay cases/demo-regression
run uv run --frozen gate replay cases/demo-missing-evidence
run uv run --frozen gate validate --trials 20 --out .runtime/validation.jsonl
run uv run --frozen gate canary-demo --out .runtime/canary.jsonl
