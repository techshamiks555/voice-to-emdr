# Enterprise Sandbox: design note

Status: Design (not built). Last updated 2026-11-21.

## Problem

Agents that integrate with enterprise systems need hostile, realistic surfaces and verifiers they cannot game.

## Approach

Containerised legacy services with seeded faults, closed-world state diffs as verifiers, and a stricter hidden check never used as reward.

## Budgets

4 hours of model time; the stack starts in under 2 minutes.

## Alternatives rejected

LLM judges as verifiers; a single verifier used both as reward and as the check.

## Risks

Rootless containers on the build machine may limit some services.
