# Data card: openFDA device adverse event export, 2023 Q4 part 7 of 7

- Name: `device-event-2023q4-p7`
- Source URL: https://download.open.fda.gov/device/event/2023q4/device-event-0007-of-0007.json.zip
- Source page: https://open.fda.gov/apis/device/event/
- Licence and terms: CC0 1.0 public domain dedication (openFDA terms), except GMDN content, which is stripped. (https://open.fda.gov/license/)
- Downloaded (UTC): 2026-11-20T21:28:33Z
- Size: 4703833 bytes
- SHA-256: `92a9863114189e4089717c96bd03b5a1d924592b66f95fe9de8a1638e0538337`
- Stored: under `data/` (git-ignored); not redistributed by this repository.
- Records: 3619
- Split role: train
- GMDN fields removed: 0
- Narrative scrub replacements: {"AGE": 2, "EMAIL": 7, "MRN": 2, "SSN": 4, "ZIP": 1}
- Residual pattern hits after scrub: {}
- Processing: GMDN keys stripped at any depth; narratives scrubbed by `mdrkit.pii.scrub` before storage; fields reduced to those later modules use.
- Limitations: one partition part as published by openFDA, not a random sample; FDA codes in reports are silver labels assigned by reporters and FDA staff; narratives are as submitted, with FDA redactions such as (b)(6).
