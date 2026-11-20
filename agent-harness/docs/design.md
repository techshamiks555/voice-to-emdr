# Agent Harness: design note

Status: Design (not built). Last updated 2026-11-20.

## Problem

Agent quality claims need repeated trials, hidden checks and traces that can be triaged after the fact.

## Approach

A readable loop with explicit budgets, MCP tools from other modules, sandboxed tool code, and OpenTelemetry GenAI traces archived per run.

## Budgets

6 hours of model time; each task under 2 minutes and 20 tool calls.

## Alternatives rejected

Hiding the loop inside a framework; single-trial pass rates.

## Risks

Local models may fail most tasks, leaving little signal to compare harness variants.
