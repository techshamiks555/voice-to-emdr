# Command contract from AGENTS.md section 8. Every target runs from the repository root.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

UV ?= uv
RUN := $(UV) run --frozen
CORE := packages/loopkit packages/mdrkit packages/recordkit
MODULES := ontology-studio finetune-eval agent-harness enterprise-sandbox voice-intake release-gate product
P ?=
M ?=
TEST_DIRS := $(if $(P),$(P),$(CORE) $(MODULES))
# Statistics code outside the core packages is type-checked too (AGENTS.md section 7).
DEMO_DIRS := ontology-studio enterprise-sandbox release-gate agent-harness voice-intake finetune-eval product
STATS := finetune-eval/src/finetune_eval/judge.py finetune-eval/src/finetune_eval/judge_report.py \
	finetune-eval/src/finetune_eval/prefaudit.py finetune-eval/src/finetune_eval/coding.py \
	finetune-eval/src/finetune_eval/coding_report.py agent-harness/src/agent_harness/context.py \
	agent-harness/src/agent_harness/report.py release-gate/src/release_gate/rules.py \
	release-gate/src/release_gate/validate.py release-gate/src/release_gate/report.py \
	voice-intake/src/voice_intake/wer.py voice-intake/src/voice_intake/report.py
TYPED := $(foreach d,$(TEST_DIRS),$(if $(filter packages/%,$(d)),$(d)/src,)) \
	$(foreach f,$(STATS),$(if $(filter $(firstword $(subst /, ,$(f))),$(TEST_DIRS)),$(f),))

define not_built
	@echo "$(1): not built yet ($(2)). See .private/BUILD_STATE.md." >&2; exit 2
endef

.PHONY: help setup data test ledgers claims-check aims-check audit-verify diagrams demos e2e \
	workbench split-check split site-export cv-export verify secret-scan

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | sort

setup: ## install the workspace and pre-commit hooks
	$(UV) sync --all-packages --frozen
	$(RUN) pre-commit install

data: ## download, pin, strip and scrub the datasets into data/
	$(RUN) mdrkit data --data-dir data

test: ## lint, type-check and test everything, or one folder with P=<dir>
	$(RUN) ruff check $(TEST_DIRS) scripts
	$(RUN) ruff format --check $(TEST_DIRS) scripts
	$(if $(strip $(TYPED)),$(RUN) mypy $(TYPED),@true)
	@status=0; for d in $(TEST_DIRS); do \
	  if compgen -G "$$d/tests/test_*.py" > /dev/null; then \
	    echo "== pytest $$d"; $(RUN) pytest $$d/tests || status=1; \
	  else echo "== pytest $$d: no tests yet"; fi; \
	done; exit $$status

ledgers: ## regenerate every ledger from cached model outputs, offline
	$(RUN) loopkit ledgers --root . --check

claims-check: ## every published number maps to a ledger row
	$(RUN) loopkit claims-check --root . --extra .private/cv/projects.md

aims-check: ## governance evidence complete and fresh; writes the SoA draft
	$(RUN) aims check --root .

audit-verify: ## recompute audit hash chains and check signatures
	@if [ -n "$${RECORDKIT_DSN:-}" ]; then $(RUN) recordkit audit-verify; \
	else echo "RECORDKIT_DSN unset: verifying a throwaway database from the scripted flow"; \
	$(RUN) recordkit audit-verify --demo; fi

diagrams: ## regenerate the README Mermaid diagrams from code
	$(RUN) python scripts/diagrams.py

demos: ## re-record demos from their committed scripts (asciinema; models needed where the script says)
	@for d in $(DEMO_DIRS); do \
	  if [ -f $$d/demo/demo.sh ]; then \
	    echo "== $$d"; (cd $$d && asciinema rec --overwrite -q --cols 120 --rows 40 -c "bash demo/demo.sh" demo/demo.cast) || exit 1; \
	  fi; \
	done

e2e: ## run the Voice-to-eMDR flow end to end from cached outputs
	cd product && $(RUN) v2e e2e --card card-5-0007

workbench: ## start the Quality Workbench, its database and the sandbox services locally
	cd enterprise-sandbox && $(RUN) sandbox serve

split-check: ## split each module (or M=<dir>), install it alone, run its tests and quickstart
	$(RUN) python scripts/split_check.py $(M)

split: ## update the local split branch split/<dir> for M=<dir>
	@test -n "$(M)" || { echo "usage: make split M=<dir>" >&2; exit 2; }
	$(RUN) python scripts/split.py $(M)

site-export: ## write site-export/ from project.json and docs/page.md
	$(RUN) python scripts/site_export.py

cv-export: ## write .private/cv/ from project.json, ledgers and the owner's links
	$(RUN) python scripts/cv_export.py

secret-scan: ## scan the tracked tree and the full git history for secrets
	$(RUN) python scripts/secret_scan.py --tree --history

verify: ## everything CI runs, plus the secret scan
	$(MAKE) test
	$(MAKE) ledgers
	$(MAKE) claims-check
	$(MAKE) aims-check
	$(MAKE) audit-verify
	$(RUN) python scripts/diagrams.py --check
	$(MAKE) secret-scan
	$(MAKE) split-check
