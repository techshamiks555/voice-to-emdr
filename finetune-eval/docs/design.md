# Fine-Tune and Eval: design note

Status: Design (not built). Last updated 2026-11-21.

## Problem

Judges and tuned models are only useful when their agreement and quality are measured with intervals on the task they serve.

## Approach

Seeded, cached judge runs scored with agreement statistics from loopkit; time-split training data; every serving configuration scored on the same evals.

## Budgets

8 hours of model time; GPU training limited to a 6 GB laptop GPU.

## Alternatives rejected

Raw pass rates without intervals; a judge from the same family as the system under test.

## Risks

Small local models give wide intervals; GPU memory limits the base model size.
