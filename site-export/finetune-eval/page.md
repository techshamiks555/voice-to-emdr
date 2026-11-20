# Fine-Tune and Eval

## Status

Design (not built), 2026-11-20.

## Claim

No measured result yet. This module will measure judge agreement (Gwet's AC2 and Krippendorff's alpha) against MT-Bench human judgments, and coding F1 for each serving configuration.

## How it works

Validate LLM judges against human labels, audit preference data, tune a small open model for IMDRF coding, and score every serving configuration before reporting its latency.
