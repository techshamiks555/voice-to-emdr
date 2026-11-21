# Release Gate: design note

Status: Design (not built). Last updated 2026-11-21.

## Problem

Model snapshots, prompts, retrieval indexes, ontology releases and harness settings change as often as code, and each can quietly break a regulated workflow. They need the same promotion discipline as code: evidence before merge, a decision that can be reproduced later, a staged rollout that backs out on its own, and a named human who approves production.

## Approach

- One contract for every module: an eval manifest naming suites, the raw file with per-item scores, the run metadata required and the gate rules. The gate reads manifests and committed results at two revisions, so a decision is a pure function of the repository.
- Paired evidence only. A regression blocks when a paired bootstrap interval lies wholly on the worse side or when a betting e-process rejects; raw floors never block. Zero-tolerance suites (any missed reportable case in the golden suite) block on a single miss.
- Fail closed: a missing file, missing metadata, too few shared items or a rule without an item-score location blocks.
- Governance is a rule like any other: `aims check` runs on the candidate tree.
- Decisions freeze into case folders and replay offline, which also makes the gate testable from a split copy.
- Bundles hash every artifact and lineage file and record the gate decision. Promotion and rollback are recordkit exports refused by the database without a human signature on the exact version; the gate submits and waits.
- The canary uses an anytime-valid test so it can stop at any request without inflating false alarms.

## Budgets

- A replayed decision in well under five minutes on a laptop (the quickstart takes about a minute, mostly `uv sync`).
- Gate validation: 200 seeded trials per kind; known false-block rate reported with its interval.
- Model time: none. The gate replays results; it never calls a model.

## Alternatives rejected

- Raw metric floors: they flap on noise and miss paired regressions hidden in a stable mean.
- Re-running every eval in CI: needs model servers and keys; cached results and committed raw files are the evidence instead.
- A hosted model registry: promotion has to be a signed record with an audit trail, which recordkit already provides.
- Fixed-sample canary tests checked repeatedly: peeking inflates the false-alarm rate.

## Risks

- Small eval sets make paired tests underpowered: a drop of one percent of a few hundred items is usually missed (see RG-L001 in the README). The README reports detection by size instead of a single catch rate.
- The gate trusts committed raw files; a forged raw file passes unless review catches it. The seeded-regression demo marks its edit in the file's metadata for this reason.
- The canary demo uses stub endpoints; a real canary needs a traffic router in front of real serving.
- Production promotion is drafted but not exercised with a real approver in this build; the owner's signature is listed as a deferred step.
