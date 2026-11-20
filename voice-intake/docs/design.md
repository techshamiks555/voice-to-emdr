# Voice Intake: design note

Status: Design (not built). Last updated 2026-11-20.

## Problem

Regulated intake needs identifiers captured exactly and every extracted fact tied to a timed quote.

## Approach

STT with word timestamps feeding the mdrkit planner and grounding verifier; identifiers read back for confirmation.

## Budgets

Turn latency target under 2 s p95 on the build machine; 3 hours of model time.

## Alternatives rejected

Free-form LLM questioning for decision-critical facts.

## Risks

CPU-only speech models may miss the turn latency budget.
