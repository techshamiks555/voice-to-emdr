# Fine-Tune and Eval: design note

Status: Design (not built). Last updated 2026-11-21. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

Two model questions sit under the intake product. Can a small local model judge answers well enough to stand in for people on routine checks, and how well does a served model code device problems into IMDRF Annex A terms? Both answers are only useful with intervals, on the task they serve, with the serving setting's quality reported before its speed. Tuning a model for coding needs the same discipline: a time split that is never crossed, preference data audited for the biases that DPO learns, and a reward that cannot be gamed silently.

## Approach

- **Judge validation.** MT-Bench human pairwise judgments (CC BY 4.0), sampled with a seed, stratified by turn and by the human majority verdict. Each judge is pinned by digest, sees every item in both answer orders (a verdict that flips with the order counts as a tie) and runs three times at temperature 0; the three runs of one prompt go back to back so the server's prompt cache serves them. Two families: Llama 3.2 3B and Qwen3 4B. Agreement with the human majority is Gwet's AC2 (quadratic weights) and Krippendorff's alpha (ordinal), with unit-bootstrap intervals; position, length and format probes and judge-to-judge error dependence come from the same runs. GPT-4's published verdicts on the same items are a reference point, not ground truth.
- **Preference audit.** Before any DPO run: chosen-longer share, chosen-shown-first share, list and affirmative-opening asymmetries, near-duplicates and refusal skew, with Wilson intervals for shares. Applied to the MT-Bench human pairs and to the coding DPO pairs.
- **Coding eval and serving configurations.** openFDA device reports from the 2025 Q1 partition, narratives scrubbed, with silver gold codes (FDA device-problem terms mapped to IMDRF codes) and twenty candidates per report from ontology-studio's code suggestion (a pinned artifact). Scores: exact and hierarchical micro-F1, macro-F1, invalid-code share, and the candidate ceiling. Serving configurations differ by model and by decoding (schema-constrained or free); each configuration's F1 is reported with its latency, never latency alone.
- **Training (scripts, not run in this build).** QLoRA SFT, a reward model, DPO and GRPO with TRL 1.18.2 on Qwen2.5-1.5B-Instruct (pinned revision), trained only on the 2023 period; CAFT (Casademunt et al.) against a manufacturer-identity shortcut, after a check that manufacturer identity carries signal at all. Run cards record the base revision, the adapter digest and the config hash, which together form the snapshot id of a tuned model. The scripts pass CPU smoke tests on a 135M model; real runs need a CUDA GPU, which failed to initialise on the build machine.

## Budgets

- Model time: 8 hours on the build laptop CPU; judge sample of 90 items in 540 calls per judge; coding at 60 reports per configuration (40 for the 8B model). The plan said 100 and 60; the coding runs were cut after the first long job failed and had to be redone inside the remaining budget.
- Training: up to 10 GPU hours when a CUDA GPU is available (none in this build).
- Error: report every agreement figure with its interval; with 90 items, differences smaller than the interval width are not claimed.

## Alternatives rejected

- A judge from the same family as the system it scores: shared blind spots.
- A single run per judge: hides nondeterminism; three runs cost little with the prompt cache.
- Latency-only serving comparisons: a faster configuration that codes worse is not better.
- Training on all periods: leaks the test period into training.

## Risks

- Small local judges may agree poorly with people; the module reports that rather than tuning the prompt on the evaluation items.
- Silver codes from FDA term mapping are not expert labels; the coding figures measure agreement with them.
- No training result exists in this build; the scripts are smoke-tested only.
