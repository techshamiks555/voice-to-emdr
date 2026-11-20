# Data card: openFDA device adverse event export, 2025 Q1 part 8 of 8

- Name: `device-event-2025q1-p8`
- Source URL: https://download.open.fda.gov/device/event/2025q1/device-event-0008-of-0008.json.zip
- Source page: https://open.fda.gov/apis/device/event/
- Licence and terms: CC0 1.0 public domain dedication (openFDA terms), except GMDN content, which is stripped. (https://open.fda.gov/license/)
- Downloaded (UTC): 2026-11-20T21:28:47Z
- Size: 26257924 bytes
- SHA-256: `2c6a1d5232e1027441e4b2562225b250a84fdf8069beb7e790ee2c1a51602437`
- Stored: under `data/` (git-ignored); not redistributed by this repository.
- Records: 20251
- Split role: test
- GMDN fields removed: 0
- Narrative scrub replacements: {"EMAIL": 49, "MRN": 35, "PHONE": 3, "SSN": 90, "ZIP": 5}
- Residual pattern hits after scrub: {}
- Processing: GMDN keys stripped at any depth; narratives scrubbed by `mdrkit.pii.scrub` before storage; fields reduced to those later modules use.
- Limitations: one partition part as published by openFDA, not a random sample; FDA codes in reports are silver labels assigned by reporters and FDA staff; narratives are as submitted, with FDA redactions such as (b)(6).
