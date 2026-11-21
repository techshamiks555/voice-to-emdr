# Citations: release-gate

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules; the statistics sources (paired bootstrap, betting e-process) are listed there under loopkit.

## Statistics and methods

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Dror, Baumer, Shlomov and Reichart (2018), "The Hitchhiker's Guide to Testing Statistical Significance in Natural Language Processing", ACL (CC BY 4.0) | https://aclanthology.org/P18-1128/ | 2026-11-21 | Paired tests, including the paired bootstrap, for two systems scored on the same items |
| Johari, Pekelis and Walsh, "Always Valid Inference: Bringing Sequential Analysis to A/B Testing" (arXiv 1512.04922) | https://arxiv.org/abs/1512.04922 | 2026-11-21 | Continuous monitoring with always-valid tests does not inflate the type I error: why the canary may check after every request |
| Howard, Ramdas, McAuliffe and Sekhon, "Time-uniform, nonparametric, nonasymptotic confidence sequences" (arXiv 1810.08240) | https://arxiv.org/abs/1810.08240 | 2026-11-21 | Coverage at all stopping times for sequential monitoring |
| Google SRE book, "Service Level Objectives"; SRE workbook, "Implementing SLOs" | https://sre.google/sre-book/service-level-objectives/ ; https://sre.google/workbook/implementing-slos/ | 2026-11-21 | Definitions of SLI, SLO and error budget used for the latency rule |

## Closest tools and prior art

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| promptfoo GitHub Action and CI/CD docs (MIT; npm 0.126.0) | https://www.promptfoo.dev/docs/integrations/github-action/ ; https://www.promptfoo.dev/docs/integrations/ci-cd/ | 2026-11-21 | Before-and-after LLM eval in pull requests with a fixed pass-rate or error threshold |
| DeepEval CI/CD unit testing docs (Apache-2.0; PyPI 4.3.4) | https://deepeval.com/docs/evaluation-unit-testing-in-ci-cd | 2026-11-21 | LLM eval assertions run through pytest in CI |
| Argo Rollouts analysis (Apache-2.0) | https://argo-rollouts.readthedocs.io/en/stable/features/analysis/ | 2026-11-21 | Metric analysis decides canary promotion or abort and rollback |
| Flagger deployment strategies (Apache-2.0) | https://fluxcd.io/flagger/usage/deployment-strategies/ | 2026-11-21 | Canary analysis with a failed-check threshold before rollback |
| MLflow Model Registry (Apache-2.0; 3.18.0) | https://mlflow.org/docs/latest/ml/model-registry/ | 2026-11-21 | Model versions, aliases and lineage: the registry idea behind the promotion pointer |
| SLSA build provenance v1.2 | https://slsa.dev/spec/v1.2/build-provenance | 2026-11-21 | Provenance with subject digests: prior art for content-hashed bundles with lineage (v1.0 is retired) |
| Sigstore overview | https://docs.sigstore.dev/about/overview/ | 2026-11-21 | Signing and verifying artifacts: prior art, not used here |

## GitHub Actions and CLI

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| GitHub Docs, metadata syntax for actions; creating a composite action | https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax ; https://docs.github.com/en/actions/tutorials/create-actions/create-a-composite-action | 2026-11-21 | `runs.using: composite`, required `shell` on run steps, inputs and outputs, step outputs through `$GITHUB_OUTPUT` (used by `action.yml`) |
| actions/checkout v7.0.1 and astral-sh/setup-uv v10.4.0 releases (MIT) | https://api.github.com/repos/actions/checkout ; https://api.github.com/repos/astral-sh/setup-uv | 2026-11-21 | Commit SHAs used to pin both actions |
| GitHub CLI manual, `gh pr create` | https://cli.github.com/manual/gh_pr_create | 2026-11-21 | Flags for the drafted demo pull request commands (the owner runs them) |
