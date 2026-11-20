# Fine-Tune and Eval (`finetune-eval/`)

**Status: Design (not built)** (last updated 2026-11-21)

**Claim:** No measured result yet. This module will measure judge agreement (Gwet's AC2 and Krippendorff's alpha) against MT-Bench human judgments, and coding F1 for each serving configuration.

Validate LLM judges against human labels, audit preference data, tune a small open model for IMDRF coding, and score every serving configuration before reporting its latency.

## Run it

Not built yet. The quickstart is added when the module runs end to end.

## How it works

See [docs/design.md](docs/design.md) for the design note.

## Evals, serving and agents

- **Evals:** Judge validation, coding and extraction F1, CAFT out-of-distribution gap, reward hacking checks. Not run yet.
- **Serving:** Quality-latency-cost Pareto over engines, quantization and caching settings. Not run yet.
- **Agents:** The tuned model as agent backbone; GRPO on agent tasks is a stretch goal. Not built yet.

## Built on

Sources are opened and logged in [CITATIONS.md](CITATIONS.md) during this module's build step. None are cited yet.

## Evidence ledger

No ledger rows yet.

## What went wrong

Main risk for this design: Small local models give wide intervals; GPU memory limits the base model size.

## Skills shown

Planned: LLM-as-judge, parameter-efficient fine-tuning, preference optimization, GRPO, concept ablation fine-tuning, quantization, structured output.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
