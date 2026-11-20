# Data card: openFDA device adverse event export, 2023 Q2 part 7 of 7

- Name: `device-event-2023q2-p7`
- Source URL: https://download.open.fda.gov/device/event/2023q2/device-event-0007-of-0007.json.zip
- Source page: https://open.fda.gov/apis/device/event/
- Licence and terms: CC0 1.0 public domain dedication (openFDA terms), except GMDN content, which is stripped. (https://open.fda.gov/license/)
- Downloaded (UTC): 2026-11-20T21:28:20Z
- Size: 15161078 bytes
- SHA-256: `e1238799665f05dbe475fe447c849601e57f6b404e5d4678ee937637af9c42cd`
- Stored: under `data/` (git-ignored); not redistributed by this repository.
- Records: 13295
- Split role: train
- GMDN fields removed: 0
- Narrative scrub replacements: {"EMAIL": 25, "MRN": 15, "PHONE": 6, "SSN": 61, "ZIP": 8}
- Residual pattern hits after scrub: {}
- Processing: GMDN keys stripped at any depth; narratives scrubbed by `mdrkit.pii.scrub` before storage; fields reduced to those later modules use.
- Limitations: one partition part as published by openFDA, not a random sample; FDA codes in reports are silver labels assigned by reporters and FDA staff; narratives are as submitted, with FDA redactions such as (b)(6).
