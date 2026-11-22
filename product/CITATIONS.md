# Citations: product

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules. The modules this folder composes keep their own sources in their own `CITATIONS.md`.

## Regulation and FDA sources

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| eCFR 21 CFR Part 803, Medical Device Reporting (up to date as of 2026-11-18) | https://www.ecfr.gov/current/title-21/chapter-I/subchapter-H/part-803 | 2026-11-20 | The paragraphs the rule engine cites on every triage outcome (rule table in the root README) |
| eCFR 21 CFR Part 11, Electronic Records; Electronic Signatures (up to date as of 2026-11-18) | https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-11 | 2026-11-20 | The records the Workbench writes are modeled on 11.10(e), 11.50 and 11.70 (context only; no compliance claim) |
| FDA, Electronic Medical Device Reporting (eMDR) | https://www.fda.gov/medical-devices/mandatory-reporting-requirements-manufacturers-importers-and-device-user-facilities/emdr-electronic-medical-device-reporting | 2026-11-20 | Manufacturers submit MDRs electronically through the FDA gateway; here the gateway is a local mock and nothing is sent |
| FDA, Form FDA 3500A (09/2025) and its instructions | https://www.fda.gov/media/69876/download ; https://www.fda.gov/media/133177/download | 2026-11-20 | Sections and items the case model maps |
| FDA, eMDR System Enhancements | https://www.fda.gov/medical-devices/emdr-electronic-medical-device-reporting/emdr-system-enhancements | 2026-11-20 | eMDR consolidation with AEMS deployed 2026-07-27 |

## Closest existing tools and prior art

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Veeva Vault QMS product page | https://www.veeva.com/products/vault-qms/ | 2026-11-22 | A commercial quality management system that handles complaints with other quality processes, and shows AI agent prototypes for complaint intake: the closest existing tool class |
| Pipecat, LiveKit Agents | https://github.com/pipecat-ai/pipecat ; https://github.com/livekit/agents | 2026-11-21 | Open-source voice-agent frameworks (closest tools for the call stage; see voice-intake) |
| AWS, S3 Object Lock (Amazon S3 user guide) | https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html | 2026-11-22 | In compliance mode a locked object version cannot be overwritten or deleted by any user; named as the production mapping of the write-once store, not deployed |

## Tooling

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Playwright for Python on PyPI, 1.65.2 | https://pypi.org/pypi/playwright/1.65.2/json | 2026-11-22 | Apache-2.0; drives the scripted browser walk through the Workbench (optional `browser` extra) |
| asciinema on PyPI, 2.4.0 | https://pypi.org/pypi/asciinema/json | 2026-11-22 | GPLv3 or later; records the terminal demo; used as a tool, not bundled |
| SciPy `binomtest` documentation | https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.binomtest.html | 2026-11-20 | Clopper-Pearson exact intervals on the sweep shares (through loopkit) |
| Wikipedia, "Rule of three (statistics)" | https://en.wikipedia.org/w/api.php?action=parse&page=Rule_of_three_(statistics) | 2026-11-20 | Exact zero-event upper bound (1 - p)^n = alpha used for zero misses |

## Dropped or not matching

- FDA eSubmitter pages (https://www.fda.gov/industry/fda-esubmitter): the FDA site refused automated fetches on 2026-11-22 (every fda.gov page returned HTTP 404 to scripts, including the home page), so eSubmitter is not cited as a closest tool.
