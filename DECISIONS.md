# Decisions

Judgment calls made during the unattended build, one line each with the reason. Newest last.

- 2026-11-20: The clone held no commits and none of the earlier five-tool code at the start of the build, so every module is built from scratch; nothing is migrated and no earlier ledger row is reused.
- 2026-11-20: `AGENTS.md` stays untracked because the owner's `.gitignore` lists it; committing it would be hard to undo. The self-ignore line for `.gitignore` was removed so the ignore rules (including `.private/`, `.env` and `data/`) ship with every clone.
- 2026-11-20: Python 3.12 for the workspace (current NumPy requires it; the host has CPython 3.12.16).
- 2026-11-20: Distribution names carry a `v2e-` prefix because `loopkit`, `finetune-eval`, `agent-harness` and `release-gate` are taken on PyPI (checked 2026-11-20). Import names stay `loopkit`, `mdrkit`, `recordkit`, `ontology_studio` and so on. Nothing is published to PyPI.
- 2026-11-20: Core package tags are `loopkit/vX.Y.Z`, `mdrkit/vX.Y.Z`, `recordkit/vX.Y.Z` (folder name under `packages/`), matching the `<folder>/vX.Y.Z` pattern used for modules.
- 2026-11-20: Secret scan uses detect-secrets 1.5.0 (installed through uv) plus explicit token patterns, over the tracked tree and every commit's added lines; gitleaks is not available through a package manager on this host.
- 2026-11-20: Reachable targets from preflight: two local model families through Ollama (Llama and Qwen), an RTX 4050 laptop GPU with 6 GB VRAM (small-model QLoRA possible), rootless Podman with docker-compose for containers, zero cash. Targets stay as the owner set them; labels follow evidence.
- 2026-11-20: Split branches carry no `uv.lock`: their sources point at umbrella tags that do not exist on GitHub until the owner pushes. Module CI runs `uv sync` without `--locked`; the owner locks each split repository after the first push.
- 2026-11-20: All dates in the repository are UTC (the build machine runs on IST, 5.5 hours ahead).
