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
- 2026-11-21: ontology-studio mints project IRIs under `urn:v2e:` (concepts `urn:v2e:imdrf:<code>`), so no IRI implies a website that does not exist. IMDRF codes are the stable identifiers.
- 2026-11-21: Term labels and definitions (FDA preferred terms harmonised with IMDRF wording) are read from the pinned local download at build time and are never committed; committed artifacts (release index, notes, ID-only packs, raw benchmark results, caches) carry codes only. Cached model requests keep no prompt text.
- 2026-11-21: The ontology build uses the archived NCI EVS file (version 26.08e, dated URL) instead of the moving "current" file, so the pin stays valid when NCI publishes a new monthly version.
- 2026-11-21: OWL 2 RL (owlrl) for the project's own 21 CFR 803 classes; SHACL checks the SKOS terminology. Whole-graph SHACL checks use SPARQL targets (SHACL Advanced Features) because per-node SPARQL constraints took over a minute on the full release.
- 2026-11-21: The search benchmark's GraphRAG and HyperGraphRAG strategies are simplified re-implementations over the existing ontology graph and n-ary facts, not the papers' official code, which builds graphs from free text with an LLM.
- 2026-11-21: The agentic retriever's strategy chooser is llama3.2:3b (Meta family), separate from the qwen family used elsewhere; it only routes retrieval and is not a judge.
- 2026-11-20: CUDA initialisation fails on the build machine (cuInit error 999), so the run follows the 'No CUDA GPU' path: models run on CPU through Ollama, GPU serving is not run, and training ships as scripts deferred to the owner. Experiment sizes are scaled to CPU speed.
