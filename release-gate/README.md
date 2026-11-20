# Release Gate (`release-gate/`)

**Status: Design (not built)** (last updated 2026-11-20)

**Claim:** No measured result yet. This module will measure seeded regressions caught out of planted and false blocks on clean changes.

Content-hashed release bundles, eval-manifest gates with paired tests and e-processes, canary with rollback, and signed promotions recorded in an audit trail.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Gate validation: seeded regressions caught, false blocks, time to rollback. Not run yet.
- **Serving:** Canary and shadow splits, SLO checks, rollback. Not run yet.
- **Agents:** Gates harness changes with the agent suites. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: Small eval sets make paired tests underpowered; the gate must report that.

## Skills shown

Planned: Release gating, reproducibility, canary deployment, tracing and observability, audit trail, evaluation frameworks.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
