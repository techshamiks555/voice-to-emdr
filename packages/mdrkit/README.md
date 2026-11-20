# mdrkit

Core package of the Voice-to-eMDR umbrella repository: the complaint case model, the grounding verifier, the 21 CFR 803 rule engine with triage and deadlines, the device-risk table, the follow-up planner, the ontology release loader, the data pipeline and seeded synthetic generators. This is a demonstration: it is not a medical device and its triage is not fit for real reporting decisions.

## What it provides

- `mdrkit.case`: Pydantic models mapped to Form FDA 3500A items (09/2025 edition). Every fact is a `Grounded` value with evidence (utterance ID, start and end time, verbatim quote), a source (AI or human) and a status. The extraction JSON Schema, the planner's facts, the Workbench form and the eMDR field paths are generated from these models.
- `mdrkit.grounding`: a quote must appear verbatim (up to case and punctuation) in a caller utterance, its times must match the STT word timings, and identifiers and dates must be readable from the quoted words. A failing field is marked unsupported and its value cleared.
- `mdrkit.rules`: deterministic triage into emergency now, 5-day review, 30-day reportable, not reportable or needs human, with the 21 CFR 803 paragraph behind each step and a deadline counted from the awareness date (the 30-day calendar deadline, or the 5-day work-day deadline that skips weekends and Federal holidays). It reads only grounded or human-confirmed facts. Uncertainty never resolves to not reportable without a human. Its labels are rule-derived.
- `mdrkit.risk_table`: whether a malfunction would be likely to cause or contribute to death or serious injury if it recurred comes from a versioned table, derived from the FDA product classification flags and curated overrides with written rationales (awaiting owner review), never from an LLM.
- `mdrkit.planner`: the next question comes from the facts the case and the rules still need, in a fixed priority order; decision-critical questions use fixed templates; identifiers are read back. The fixed disclaimer, escalation and no-advice scripts live here.
- `mdrkit.datasets`: `make data` downloads pinned sources (size, SHA-256, download date), strips GMDN fields at any depth, scrubs personal data from narratives and writes data cards to `datacards/`. Downloads stay in the git-ignored `data/` folder.
- `mdrkit.synthetic`: seeded scenario cards (labelled `synthetic: true`, fictional brands and identifiers, real FDA product codes) and simulated call transcripts with word timings and gold evidence.
- `mdrkit.ontology`: reads a pinned ontology release lookup pack from ontology-studio and refuses one whose hash does not match its pin. It never builds or edits the ontology.

## Commands

```bash
uv run mdrkit data                 # download, pin, strip and scrub into data/
uv run mdrkit risk-table           # rebuild the device-risk table from the pinned foiclass file
uv run mdrkit schema extraction    # JSON Schema for LLM extraction, generated from the case model
uv run mdrkit generate --n 200 --calls --out data/synthetic
```

## Data and licences

See `datacards/` for each source's URL, licence, download date, size and checksum. openFDA data is CC0 except GMDN content, which is removed. The FDA classification file is a US government work. The NCI EVS CDRH subset file is read locally; its own reuse terms are not verified, so no labels from it are committed. Runtime dependencies: Pydantic (MIT), PyYAML (MIT).

Licence: AGPL-3.0-or-later.
