# Voice-to-eMDR (`product/`)

**Status: Design (not built)** (last updated 2026-11-20)

**Claim:** No measured result yet. This module will measure end-to-end triage recall by category on seeded synthetic calls, reported as misses out of reportable cases with an upper bound.

The six modules composed into one intake and triage prototype: a synthetic complaint call becomes a grounded case record, triaged by deterministic rules and signed by a human before a mock eMDR is built. Demonstration only: not a medical device, nothing is sent to the FDA.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Golden regression suite; end-to-end triage recall by category. Not run yet.
- **Serving:** End-to-end latency and cost per call. Not run yet.
- **Agents:** The full intake agent with human sign-off. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: Built last; any module below Demo on bundled data keeps the product at Design.

## Skills shown

Planned: Voice agents, transcript grounding, human-in-the-loop review, electronic signatures, audit trail.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
