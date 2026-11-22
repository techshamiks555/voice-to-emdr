#!/usr/bin/env bash
# Fine-Tune and Eval demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Runs for real from the finetune-eval folder with no model server, key or network: judge items
# are replayed with every reply served from the committed cache and their verdicts checked
# against the raw file, then the coding and serving report is rebuilt from the raw files.
set -euo pipefail
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen fe-eval replay-judge --judge qwen3-4b --items 3
run uv run --frozen fe-eval replay-judge --judge llama3.2-3b --items 3
run uv run --frozen fe-eval coding-report
