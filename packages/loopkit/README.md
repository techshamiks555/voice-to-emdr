# loopkit

Core package of the Voice-to-eMDR umbrella repository: statistics, the evidence ledger, the cached model client and trace export. Every module reports its numbers through it.

## What it provides

- `loopkit.stats`: percentile bootstrap intervals, paired bootstrap (vectorised and for non-decomposable metrics such as F1), paired sign-flip permutation test, Wilson and Clopper-Pearson intervals, the exact upper bound for zero events, pass^k and pass@k estimators, latency percentiles with run-level bootstrap intervals. Defaults: `confidence = 0.95`, seeded, with at least `n_resamples = 10_000`.
- `loopkit.agreement`: Gwet's AC1 and AC2 (identity, linear, quadratic, ordinal, radical and ratio weights) and Krippendorff's alpha (nominal, ordinal, interval, ratio), with unit-bootstrap intervals.
- `loopkit.sequential`: a one-sided betting e-process (anytime-valid; reject when the capital reaches 1/alpha) and a paired regression check built on it.
- `loopkit.ledger` and `loopkit.claims`: ledger rows with provenance, validation (no model aliases, UTC run dates, committed trees, raw rows that exist) and `claims-check`, which fails on any published number that does not match a cited ledger row.
- `loopkit.client`: one model client for local Ollama and OpenAI-compatible servers. It pins a snapshot (tag plus content digest plus quantization), refuses to call a model whose digest moved, caches every request and response by hash, counts tokens and seconds, and runs offline from the cache.
- `loopkit.trace`: spans in the OpenTelemetry GenAI semantic conventions, written as OTLP/JSON lines.
- `loopkit.checkpoint`: resumable item loops that append each result as it finishes.
- `loopkit.hardware`: the hardware string serving rows must carry.

## Commands

```bash
uv run loopkit ledgers --root .        # regenerate every ledger offline from cached outputs
uv run loopkit claims-check --root .   # every published number cites a ledger row
uv run loopkit snapshot qwen3:8b       # pin a local Ollama tag
uv run loopkit hardware
```

## Tests

Known-answer tests reproduce the worked example in Krippendorff (2011) for all four metrics and agree with the `krippendorff` reference package; bootstrap and permutation results agree with SciPy's reference implementations; binomial bounds match published values. The client is tested against a local stand-in for the Ollama HTTP API, so no model is needed.

Dev-only reference packages: `krippendorff` (GPL-3.0-or-later), used by tests only and never imported by package code. Runtime dependencies: NumPy (BSD-3-Clause and others), SciPy (BSD-3-Clause), Pydantic (MIT), PyYAML (MIT).

Licence: AGPL-3.0-or-later.
