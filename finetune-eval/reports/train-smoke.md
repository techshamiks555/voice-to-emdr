# Training scripts: CPU smoke tests (2026-11-21)

Smoke tests only. They show that each script loads data from `data/train/` (built by `fe-eval training-data` from the 2023 training period), builds its trainer, takes one or two optimiser steps and writes an adapter with a run card. They make no quality claim and produce no ledger row. The real runs need a CUDA GPU, which failed to initialise on the build machine (see DEFERRED for the owner step).

Environment: separate virtual environment, CPU only; torch 2.14.0+cpu, transformers 5.22.0, trl 1.18.2, peft 0.22.0; core packages loopkit and mdrkit installed from this repository for the GRPO reward. Model: HuggingFaceTB/SmolLM2-135M-Instruct (Apache-2.0), standing in for Qwen2.5-1.5B-Instruct. Precision fp32 (bf16 needs a GPU).

| Script | Command | Result | Steps | Wall time (s) |
| --- | --- | --- | --- | --- |
| `train/sft_qlora.py` | `python train/sft_qlora.py --smoke` | exit 0, adapter and run card written | 2 | 227.4 |
| `train/reward_model.py` | `python train/reward_model.py --smoke` | exit 0, adapter and run card written | 2 | 11.8 |
| `train/dpo.py` | `python train/dpo.py --smoke` | exit 0, adapter and run card written | 2 | 239.5 |
| `train/grpo.py` | `python train/grpo.py --smoke` | exit 0, adapter and run card written (reward computed by code) | 1 | 29.65 |
| `train/caft.py` | none | not smoke-tested: it needs an SFT adapter of the real base model | - | - |

Wall times were measured while other jobs shared the CPU and say nothing about training speed. The first attempt failed for three scripts because TRL's configs default to bf16; the scripts now set `bf16=not args.smoke`.
