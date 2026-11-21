#!/usr/bin/env bash
# Agent Harness demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Runs for real from the agent-harness folder inside the umbrella repository: the probes
# need podman or docker; the trial replay needs the enterprise-sandbox MCP server and
# serves every model reply from the committed cache (no model server).
set -euo pipefail
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen harness probes --out .runtime/probes.jsonl
run uv run --frozen harness replay-trial --variant v0 --seed 1 --trial 1
run uv run --frozen harness replay-trial --variant v1 --seed 0 --trial 0
run uv run --frozen harness triage
