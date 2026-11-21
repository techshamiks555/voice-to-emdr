#!/usr/bin/env bash
# Voice Intake demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Runs for real from the voice-intake folder: the ledger is recomputed from the raw files, then
# two dialogue-eval calls are replayed with every model reply (extractor and simulated caller)
# served from the committed cache, so no model server, speech model or key is needed. Every
# call and card is synthetic.
set -euo pipefail
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen voice ledger
run uv run --frozen voice replay-call --card card-12-0002
run uv run --frozen voice replay-call --card card-12-0000
