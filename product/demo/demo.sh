#!/usr/bin/env bash
# Voice-to-eMDR recorded run, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# One live synthetic call through every stage, then the Workbench steps in a scripted
# headless browser (video: demo/workbench.webm). Needs Ollama with the pinned models,
# podman or docker, and the browser extra (uv sync --extra browser; playwright install
# chromium). Every call and case is synthetic; the signer is a fixture account labelled
# as scripted; nothing leaves the machine.
set -euo pipefail
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen python demo/record_run.py --card card-5-0046
