#!/usr/bin/env bash
# Enterprise Sandbox demo, recorded with: asciinema rec -c "bash demo/demo.sh" demo/demo.cast
# Every command below runs for real from the enterprise-sandbox folder. No model is called;
# the Workbench tests start a throwaway PostgreSQL container (podman or docker) and sign
# with fixture accounts labelled as scripted.
set -euo pipefail
run() { printf '\n$'; printf ' %q' "$@"; printf '\n'; "$@"; }

run uv run --frozen sandbox episode --policy naive --task soap_intake --seed 0 --difficulty 2 --show 6
run uv run --frozen sandbox episode --policy oracle --task soap_intake --seed 0 --difficulty 2 --show 6
run uv run --frozen sandbox episode --policy random --task rest_sync --seed 0 --difficulty 1 --show 4
run uv run --frozen pytest -vv -p no:cacheprovider tests/test_workbench.py -k "fails_closed or lowering or stale"
run uv run --frozen sandbox ledger
