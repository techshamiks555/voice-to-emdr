# Enterprise Sandbox (`enterprise-sandbox/`)

**Status: Design (not built)** (last updated 2026-11-21)

**Claim:** No measured result yet. This module will measure verifier and hidden-check pass rates for a random policy and local models, and the reward-hack log.

A legacy enterprise in containers (SOAP, rate-limited REST, SFTP feed, quality database, OIDC, eMDR gateway mock), the Quality Workbench for human sign-off, programmatic verifiers, an RL environment, and governance evidence aligned with ISO/IEC 42001 (self-assessed).

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Programmatic verifiers and hidden checks, reward-hack log, aims check, human-in-the-loop invariant tests, audit-verify. Not run yet.
- **Serving:** Fault injection and integration throughput under load. Not run yet.
- **Agents:** RL environment, MCP wrappers with scoped credentials, human approval step. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: Rootless containers on the build machine may limit some services.

## Skills shown

Planned: Sandboxed environments, verifiers, MCP servers, AI governance, AI risk assessment, AI system impact assessment, Statement of Applicability, audit trail, electronic signatures.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
