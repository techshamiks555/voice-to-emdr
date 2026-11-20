# Changelog

Dated entries for all modules, newest first. Dates are UTC.

## 2026-11-21

- Fixed: the root `.gitignore` rule `data/` also ignored `packages/mdrkit/src/mdrkit/data/` (dataset manifest and device-risk table), so a fresh clone could not import `mdrkit.data`. Found by running `make verify` in a fresh clone; the rule now covers only top-level and module-level `data/` folders, every module carries its own `.gitignore` for when it is split, and mdrkit is released as 0.1.1 (tag `mdrkit/v0.1.1`); `mdrkit/v0.1.0` lacks the data files.
- ontology-studio: Runnable. Deterministic build with PROV-O provenance and a reproducible release hash; SHACL, OWL 2 RL, immutable-ID and reference gates; recordkit-signed change requests; releases with diffs and rollback; six search strategies benchmarked on 624 questions; MCP server, HTTP API and review page; code-suggestion baseline; tag `ontology-studio/v0.1.0`.
- Corrected before publication: ontology-studio raw results first recorded the laptop GPU in their hardware string, but CUDA initialisation fails on the build machine and every model call ran on CPU. Hardware strings now say CPU only, with a correction note in each raw file.
- loopkit: cached model entries now keep no prompt or input text (an earlier patch had not applied); embeddings can be cached as float16.

## 2026-11-20

- Core packages: `loopkit` (statistics with known-answer tests, agreement coefficients, betting e-process, ledger, claims-check, cached snapshot-pinned model client, OpenTelemetry GenAI traces), `mdrkit` (case model, grounding verifier, 21 CFR 803 rule engine, device-risk table, planner, data pipeline, synthetic generators), `recordkit` (Part 11-style records on PostgreSQL with database-enforced append-only rules and fail-closed export).
- Governance skeleton in `enterprise-sandbox/governance/`: policy, scope, roles, objectives, risk criteria and impact assessment drafts awaiting owner approval; risk register v0; control map v0 (identifiers only, not checked against the standard text); incident log; `aims check` with tests.
- Bootstrap: umbrella layout, uv workspace, Makefile command contract, secret scan, split and split-check scripts, umbrella CI, module skeletons. Every module starts at Design (not built).
