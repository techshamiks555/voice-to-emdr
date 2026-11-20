# Changelog

Dated entries for all modules, newest first. Dates are UTC.

## 2026-11-20

- Core packages: `loopkit` (statistics with known-answer tests, agreement coefficients, betting e-process, ledger, claims-check, cached snapshot-pinned model client, OpenTelemetry GenAI traces), `mdrkit` (case model, grounding verifier, 21 CFR 803 rule engine, device-risk table, planner, data pipeline, synthetic generators), `recordkit` (Part 11-style records on PostgreSQL with database-enforced append-only rules and fail-closed export).
- Governance skeleton in `enterprise-sandbox/governance/`: policy, scope, roles, objectives, risk criteria and impact assessment drafts awaiting owner approval; risk register v0; control map v0 (identifiers only, not checked against the standard text); incident log; `aims check` with tests.
- Bootstrap: umbrella layout, uv workspace, Makefile command contract, secret scan, split and split-check scripts, umbrella CI, module skeletons. Every module starts at Design (not built).
