# Voice-to-eMDR: design note

Status: Design (not built). Last updated 2026-11-20.

## Problem

Show that the LLM proposes, deterministic code decides and a human signs, end to end, on one reproducible run.

## Approach

Compose the modules through their interfaces and pinned artifacts; replay a seeded synthetic call from cache.

## Budgets

2 hours of model time; the scripted run finishes offline in under 2 minutes.

## Alternatives rejected

A single monolithic agent that also decides reportability.

## Risks

Built last; any module below Demo on bundled data keeps the product at Design.
