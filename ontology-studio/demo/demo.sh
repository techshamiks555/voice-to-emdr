#!/usr/bin/env bash
# Ontology Studio demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Every command below runs for real from the ontology-studio folder. Model calls replay
# from the committed cache (LOOPKIT_OFFLINE=1), so no model server is needed.
set -euo pipefail
export LOOPKIT_OFFLINE=1
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen onto build
run uv run --frozen onto check
run uv run --frozen onto lookup A140801
run uv run --frozen onto validate demo/cr-invalid-cycle.json || echo "(rejected by the gates, as expected)"
run uv run --frozen onto demo-review demo/cr-ai-synonym.json
run uv run --frozen onto suggest "the pump delivered no insulin overnight" -k 5
run uv run --frozen onto ledger
