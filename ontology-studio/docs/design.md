# Ontology Studio: design note

Status: Design (not built). Last updated 2026-11-21.

## Problem

Downstream code (rules, coding, search) needs a terminology that changes only through reviewed, reversible steps and that every consumer can pin.

## Approach

A deterministic build from pinned sources into SKOS/OWL with PROV-O provenance, a change-request pipeline compiled to SPARQL Update behind deterministic gates and a human signature, and search indexes rebuilt per release.

## Budgets

Release build under 2 minutes on a laptop CPU; lookup p95 under 50 ms; search benchmark regenerates from cache in under 5 minutes.

## Alternatives rejected

A hosted triple store (operational weight with no gain at this size); editing the ontology in place (no review, no rollback).

## Risks

IMDRF label reuse terms are not confirmed, so labels are fetched at build time rather than redistributed; small question sets give wide intervals.
