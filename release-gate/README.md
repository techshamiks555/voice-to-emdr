# Release Gate (`release-gate/`)

**Status: Runnable** (last updated 2026-11-22)

**Claim:** On frozen ontology-studio search scores, the gate caught a planted 2% net drop in recall@5 in 0.775 [0.7108, 0.8309] of 200 seeded trials while falsely blocking 0.01 [0.0012, 0.0357] of 200 no-effect changes (RG-L002, RG-L009), run 2026-11-21 with deterministic code (no model).

A release gate for model, prompt, index, ontology and harness changes. It reads every module's eval manifest (`evals.yaml`), compares the candidate's committed per-item scores with the baseline's at another git revision, and blocks on a drop found by a paired test (bootstrap or a betting e-process, never a raw floor), on missing run metadata, on any miss in a zero-tolerance suite, on an SLO breach, on a misconfigured suite, or on a failed governance check (`aims check`). Decisions freeze into case folders that replay offline. Release bundles hash every artifact; a canary shifts traffic in steps and rolls back automatically; production promotion and rollback are recordkit exports that the database refuses without a human signature. This is part of a demonstration: it is not a medical device and nothing is sent to any regulator.

## Run it

From this folder, on a machine with `uv` (Python 3.12 is fetched by uv if missing). No model, key, database or network is needed after `uv sync`.

<!-- quickstart:start -->
```bash
uv sync
uv run gate replay cases/demo-clean
uv run gate replay cases/demo-regression
uv run gate replay cases/demo-missing-evidence
uv run gate validate --trials 20 --out .runtime/validation.jsonl
uv run gate canary-demo --out .runtime/canary.jsonl
uv run gate ledger
```
<!-- quickstart:end -->

`demo/demo.cast` (asciinema) was recorded from `demo/demo.sh`, which runs the same commands. Each replay re-decides a frozen gate run from its inputs and checks that every verdict matches the recorded one. `gate validate` plants regressions and clean changes on the frozen baseline in `cases/validation-baseline/` (the full run uses `--trials 200`). `gate canary-demo` runs the canary against local stub endpoints. `gate ledger` recomputes `ledger/ledger.jsonl` from the committed raw files.

Inside the umbrella repository the gate runs on live revisions: `uv run gate check --base main` gates the work tree, `--head <rev>` gates another revision, `--freeze <folder>` writes a replayable case and `gate bundle <module>` writes a content-hashed bundle. `action.yml` is a composite GitHub Action that runs the same check on a pull request; the umbrella CI calls it on pull requests only, so a direct push to `main` is not gated (the other CI jobs still run on it).

## How it works

- **Inputs.** A suite in a module's `evals.yaml` names the raw file that holds its per-item scores, the key fields, the score field (or a derived score such as `recall_at_5`), row filters and the run metadata it requires. The gate reads both revisions with `git show`, so a decision depends only on committed files.
- **Rules.** `paired_bootstrap`: the two-sided interval of candidate minus baseline over shared items (confidence `0.95`, `10000` resamples, seeded) lies wholly on the worse side; for 0/1 item scores the decision uses the exact one-sided sign (McNemar) test on the items that changed, at `alpha/2`, because a bootstrap over a few changed items among hundreds of ties is too eager. `eprocess`: the betting e-process of loopkit rejects "the candidate is no worse" at level `alpha = 0.05`, item by item. `zero_misses`: any failed item, an item missing from the candidate, or an empty candidate blocks. `slo_max`: a ledger value above its threshold blocks. Missing metadata (snapshot, temperature, rubric hash, as each suite requires), baseline items missing from the candidate, unreadable item scores, a rule without an item-score location, or a rule the baseline gated that the candidate removed all block: the gate fails closed.
- **Governance.** `aims check` runs on the candidate tree (a temporary worktree for a revision); a failure blocks.
- **Cases.** `--freeze` writes the inputs and verdicts; `gate replay` re-decides from the inputs alone, which is how this module's quickstart works in a split copy.
- **Bundles, promotion, rollback.** A bundle lists every artifact and lineage file (lockfile, dataset pins) with its SHA-256 and the gate decision, and hashes itself. Promotion submits the bundle as a recordkit release record and exports it to a registry environment; the database refuses the export until a human signs the exact version. A rollback adds a version to the release being restored, with the reason, and needs its own signature. The gate and the AI never sign.
- **Canary.** Traffic moves to the candidate in steps (`0.1, 0.25, 0.5, 1.0` of requests). Each candidate reply is checked against its schema; a betting e-process tests whether the failure rate exceeds the allowed rate (`0.05`) and may stop at any request; a step whose latency p95 breaches the SLO also rolls back. A canary that clears every step stops at "awaiting approval".

See [docs/design.md](docs/design.md) for budgets, rejected alternatives and risks.

## Evals, serving and agents

**Evals.** Gate validation on frozen ontology-studio scores (hybrid recall@5 per question), 200 seeded trials per kind. Planted net drops in recall@5, each carrying the same random per-item noise as the clean changes: a drop of one percent of the questions was caught in 0.26 [0.2007, 0.3266] of trials (RG-L001), two percent in 0.775 [0.7108, 0.8309] (RG-L002) and five percent in 1.0 [0.9851, 1.0] (RG-L003). Missing metadata, a zero-tolerance miss and an SLO breach were caught in every trial, 1.0 [0.9851, 1.0] each (RG-L004, RG-L006, RG-L005). Clean changes: no false block for identical or reordered results, upper bound 0.0149 (RG-L007, RG-L008); noise with no effect was blocked in 0.01 [0.0012, 0.0357] of trials (RG-L009). Small drops are hard to see on a few hundred items; the gate says so rather than flapping.

**Demo decisions.** Three local branches, frozen as cases: a documentation-only change passes; a seeded search regression (gold ids pushed out of the top five for a seeded sample of questions, marked as seeded in the raw file's metadata) blocks on both the paired bootstrap and the e-process; a removed data card blocks on the governance check. The matching pull requests are drafted for the owner to open; this build pushes nothing.

**Serving.** The canary against local stub endpoints: a candidate that breaks JSON on about a third of requests was rolled back after 22 candidate requests with 6 failures, a failure share of 0.2727 [0.1073, 0.5022] (RG-L050); a healthy candidate cleared all four steps with no failure in 159 candidate requests, upper bound 0.0187 (RG-L051), and stopped at awaiting approval.

**Agents.** The gate covers agent changes through the agent-harness and enterprise-sandbox manifests (pass^k suites and the hidden-check oracle suite); promotion of any of them needs a human signature.

## Built on

- Methods: paired bootstrap (Koehn 2004; Dror et al. 2018, ACL), betting e-processes and always-valid inference (Waudby-Smith and Ramdas; Johari et al., arXiv 1512.04922; Howard et al., arXiv 1810.08240), SLI and SLO definitions from the Google SRE book and workbook.
- Infrastructure: loopkit (statistics, ledger, manifests), recordkit (records, signatures, fail-closed export on PostgreSQL), FastAPI and uvicorn for the canary stubs, the GitHub Actions composite action format, actions pinned by commit SHA.
- Closest existing tools and the overlap: promptfoo (MIT) runs before-and-after LLM evals on pull requests with a fixed pass-rate or error threshold, and DeepEval (Apache-2.0) runs eval assertions in pytest; this gate instead blocks only on paired statistical evidence over the same items and adds metadata, zero-tolerance, SLO and governance rules. Argo Rollouts and Flagger (Apache-2.0) drive canary promotion and rollback from metric analysis in Kubernetes; the canary here is a small in-process version with an anytime-valid test. MLflow's model registry (Apache-2.0) keeps model versions and aliases; promotion here is a signed recordkit export instead. SLSA provenance is the prior art for hashed bundles with lineage. Licences and dates are in [CITATIONS.md](CITATIONS.md).

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl), each with its raw file under `ledger/raw/`, run date, config hash, hardware and git commit. No model is involved, so snapshots read "n/a".

| Rows | What |
| --- | --- |
| RG-L001 to RG-L006 | Planted regressions caught out of planted, by kind and size |
| RG-L007 to RG-L009 | Clean changes falsely blocked out of clean |
| RG-L050, RG-L051 | Canary demo: candidate failure share before the decision |

## What went wrong

The first validation flipped successes to failures and nothing else, so even the smallest planted drop was caught in every trial: one-directional changes give the bootstrap a difference that is never positive. Real changes move items both ways. The planted drops now carry the same random per-item noise as the clean changes (each changed item equally likely to get better or worse, plus the net loss), and detection of the smallest drop fell to 0.26 [0.2007, 0.3266] (RG-L001). An intermediate noise model drew the up and down counts independently, which made "clean" changes carry real net effects and inflated false blocks; it was replaced before any row was recorded. A code review then found that the paired rules ignored items the candidate dropped, that a candidate could remove its own gate rules, and that the bootstrap blocked on as few as four changed 0/1 items; all three now fail closed or use the exact sign test, and the validation rows were rerun (RG-L001 to RG-L009 are the rerun).

## Skills shown

Release gating, canary deployment, reproducibility, evaluation frameworks, audit trail, electronic signatures, human-in-the-loop review.

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
