# Release Gate: design note

Status: Design (not built). Last updated 2026-11-21.

## Problem

Model, prompt, index and ontology changes need the same promotion discipline as code, with evidence and a human approver.

## Approach

Read each module's evals.yaml, replay suites from cache, apply paired tests, and require a recordkit signature for production promotion.

## Budgets

Gate decision replays from cache in under 5 minutes; 2 hours of model time.

## Alternatives rejected

Raw metric floors as gates (they miss paired regressions and flap on noise).

## Risks

Small eval sets make paired tests underpowered; the gate must report that.
