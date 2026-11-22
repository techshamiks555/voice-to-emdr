# Citations

Index of external sources opened during this build. Each module keeps its own `CITATIONS.md`; this file lists every source cited anywhere in the repository. A source appears here only after it was opened, with the date (UTC) and the claim it supports. Sources that failed to resolve, or did not say what was expected, are listed under "Dropped or not matching".

## Licences and tooling

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| GNU Affero General Public License v3 (text) | https://www.gnu.org/licenses/agpl-3.0.txt | 2026-11-20 | Licence text in `LICENSE` and each module's `LICENSE` |
| detect-secrets on PyPI and GitHub (Yelp) | https://pypi.org/pypi/detect-secrets/json ; https://api.github.com/repos/Yelp/detect-secrets | 2026-11-20 | Secret scan tool, version 1.5.0, Apache-2.0, plugin API used by `scripts/secret_scan.py` |
| Ollama API reference | https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md ; https://docs.ollama.com/api/chat ; https://docs.ollama.com/api/tags | 2026-11-20 | `/api/chat`, `/api/tags`, `/api/embed` request and response fields used by `loopkit.client` |

## Models (all served locally by Ollama, pinned by digest)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Qwen/Qwen3-4B and Qwen/Qwen3-8B model metadata on Hugging Face (licence apache-2.0, not gated) | https://huggingface.co/api/models/Qwen/Qwen3-4B ; https://huggingface.co/api/models/Qwen/Qwen3-8B | 2026-11-21 | Licence of qwen3:4b (voice-intake extractor, finetune-eval judge and coder, enterprise-sandbox policy) and qwen3:8b |
| Qwen/Qwen2.5-14B-Instruct model metadata on Hugging Face (licence apache-2.0) | https://huggingface.co/api/models/Qwen/Qwen2.5-14B-Instruct | 2026-11-21 | Licence of qwen2.5:14b-instruct (agent-harness trials) |
| meta-llama/Llama-3.2-3B-Instruct and Llama-3.1-8B-Instruct model metadata on Hugging Face (licences llama3.2 and llama3.1, gated) | https://huggingface.co/api/models/meta-llama/Llama-3.2-3B-Instruct ; https://huggingface.co/api/models/meta-llama/Llama-3.1-8B-Instruct | 2026-11-21 | Licence identifiers of llama3.2:3b and llama3.1:8b |
| Llama 3.2 Community License Agreement (release date September 25, 2024); Llama 3.1 Community License Agreement (July 23, 2024) | https://www.llama.com/llama3_2/license/ ; https://www.llama.com/llama3_1/license/ | 2026-11-21 | Use is permitted; a product or service that contains Llama Materials displays "Built with Llama"; the 700 million monthly-active-user term does not apply here. Modules that call a Llama model say "Built with Llama" in their README |

## Statistics (loopkit)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability", UPenn ScholarlyCommons | https://repository.upenn.edu/asc_papers/43/ | 2026-11-20 | Coincidence-matrix formulation of alpha; worked example data and published values (nominal, ordinal, interval, ratio) used as known-answer tests |
| `krippendorff` package (fast-krippendorff), PyPI | https://pypi.org/pypi/krippendorff/json | 2026-11-20 | Reference implementation (GPL-3.0-or-later, test-only) reproducing the 2011 values |
| Gwet (2008), "Computing inter-rater reliability and its variance in the presence of high agreement" | https://agreestat.com/assets/paper-variance-high-agreement-2008.pdf | 2026-11-20 | Definition of the AC1 coefficient |
| irrCAC R package vignettes (Gwet), CRAN | https://cran.r-project.org/web/packages/irrCAC/vignettes/overview.html ; https://cran.r-project.org/web/packages/irrCAC/vignettes/weighting.html | 2026-11-20 | Raw-ratings AC1/AC2 formulas; published outputs on `cac.raw4raters` (AC1, quadratic AC2) used as known-answer tests; weight names |
| Koehn (2004), "Statistical Significance Tests for Machine Translation Evaluation", ACL Anthology W04-3250 | https://aclanthology.org/W04-3250/ | 2026-11-20 | Paired bootstrap resampling for comparing two systems on the same items |
| Efron and Tibshirani (1986), "Bootstrap Methods for Standard Errors, Confidence Intervals, and Other Measures of Statistical Accuracy", Statistical Science 1(1) | https://projecteuclid.org/journals/statistical-science/volume-1/issue-1/Bootstrap-Methods-for-Standard-Errors-Confidence-Intervals-and-Other-Measures/10.1214/ss/1177013815.full | 2026-11-20 | Percentile bootstrap intervals |
| SciPy `scipy.stats.bootstrap` and `binomtest` documentation | https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html ; https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.binomtest.html | 2026-11-20 | Reference implementations for the bootstrap, Wilson and Clopper-Pearson intervals |
| Waudby-Smith and Ramdas, "Estimating means of bounded random variables by betting" (arXiv 2010.09686; JRSS-B 86(1)) | https://arxiv.org/abs/2010.09686 | 2026-11-20 | Betting capital process, predictable plug-in bets, Ville's inequality for the e-process in `loopkit.sequential` |
| Ramdas, Grunwald, Vovk and Shafer, "Game-theoretic statistics and safe anytime-valid inference" (arXiv 2210.01948) | https://arxiv.org/abs/2210.01948 | 2026-11-20 | Definition of e-processes and test supermartingales; anytime-valid stopping |
| Yao et al. (2024), "tau-bench" (arXiv 2406.12045) | https://arxiv.org/abs/2406.12045 | 2026-11-20 | Definition of pass^k and its estimator C(c,k)/C(n,k) |
| Chen et al. (2021), "Evaluating Large Language Models Trained on Code" (arXiv 2107.03374) | https://arxiv.org/abs/2107.03374 | 2026-11-20 | Unbiased pass@k estimator, used for contrast with pass^k |
| Wikipedia, "Rule of three (statistics)" | https://en.wikipedia.org/w/api.php?action=parse&page=Rule_of_three_(statistics) | 2026-11-20 | 3/n approximation and the exact equation (1-p)^n = alpha behind the zero-event upper bound |
| Hanley and Lippman-Hand (1983), JAMA 249(13):1743-5, PubMed record 6827763 | https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=6827763&rettype=abstract&retmode=text | 2026-11-20 | Bibliographic record for the rule of three (full text not opened) |
| OpenTelemetry GenAI semantic conventions repository, commit 7cb940f | https://github.com/open-telemetry/semantic-conventions-genai/tree/7cb940f24deafb12198ed6566c2272cdc77093c2 | 2026-11-20 | Attribute names (`gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.*`, tool and agent attributes), span naming, Development status |
| OpenTelemetry semantic conventions v1.45.0, deprecated GenAI registry | https://raw.githubusercontent.com/open-telemetry/semantic-conventions/v1.45.0/docs/registry/attributes/gen-ai.md | 2026-11-20 | `gen_ai.system` deprecated in favour of `gen_ai.provider.name` |

## Regulation and FDA sources (mdrkit, recordkit)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| eCFR 21 CFR Part 803, Medical Device Reporting (up to date as of 2026-11-18) | https://www.ecfr.gov/current/title-21/chapter-I/subchapter-H/part-803 | 2026-11-20 | Rule engine citations: 803.3(b), (c), (h), (k), (o), (v), (w), (y) definitions; 803.50(a)(1)-(2) and (b); 803.53(a)-(b); 803.10(c); 803.20(c); 803.22; 803.52 content; 803.17, 803.18 files; 803.11 and 803.12 electronic reporting |
| eCFR 21 CFR Part 11, Electronic Records; Electronic Signatures (up to date as of 2026-11-18) | https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-11 | 2026-11-20 | Records layer modeled on 11.10(e) audit trails, 11.50 signature manifestations, 11.70 signature/record linking, 11.200 signing components (context only; no compliance claim) |
| FDA, MedWatch Forms for FDA Safety Reporting | https://www.fda.gov/safety/medical-product-safety-information/medwatch-forms-fda-safety-reporting | 2026-11-20 | Form FDA 3500A and its instructions are the mandatory reporting form |
| FDA, Form FDA 3500A (09/2025) | https://www.fda.gov/media/69876/download | 2026-11-20 | Section letters A-H used by the case model |
| FDA, Instructions for Completing Form FDA 3500A (09/2025) | https://www.fda.gov/media/133177/download | 2026-11-20 | Item numbers (A2-A4, B2, B3, B5, D1-D9, E2, E3, H1) mapped in `mdrkit.case`; B5 without personal information |
| FDA guidance, Medical Device Reporting for Manufacturers (issued 2016-11-08) | https://www.fda.gov/regulatory-information/search-fda-guidance-documents/medical-device-reporting-manufacturers | 2026-11-20 | Becoming aware (2.3), malfunction reportability criteria including life-supporting or life-sustaining devices (2.14), "likely to" presumption (2.15), 5-day reports (2.20); basis for the device-risk table |
| FDA, Electronic Medical Device Reporting (eMDR) | https://www.fda.gov/medical-devices/mandatory-reporting-requirements-manufacturers-importers-and-device-user-facilities/emdr-electronic-medical-device-reporting | 2026-11-20 | Manufacturers submit MDRs electronically; eMDR uses HL7 ICSR through the FDA gateway (not connected in this project) |
| FDA, HL7 ICSR Files (eMDR implementation package) | https://www.fda.gov/medical-devices/mandatory-reporting-requirements-manufacturers-importers-and-device-user-facilities/health-level-seven-hl7-individual-case-safety-reporting-icsr-files | 2026-11-20 | Availability of the eMDR XML schemas and examples |
| FDA, eMDR System Enhancements | https://www.fda.gov/medical-devices/emdr-electronic-medical-device-reporting/emdr-system-enhancements | 2026-11-20 | eMDR consolidation with AEMS deployed 2026-07-27 |
| FDA, MDR Data Files | https://www.fda.gov/medical-devices/medical-device-reporting-mdr-how-report-medical-device-problems/mdr-data-files | 2026-11-20 | MAUDE file list and layout; personal information removed before release; MAUDE data to become available in AEMS in 2026 |
| Emergo by UL, "Mandatory Use of EUDAMED Vigilance Module Delayed Until 2028" (2026-10-27) | https://www.emergobyul.com/news/mandatory-use-eudamed-vigilance-module-delayed-until-2028 | 2026-11-20 | Its AEMS section: MAUDE still the only public access route for device reports |
| openFDA, Device Adverse Event overview and field definitions | https://open.fda.gov/apis/device/event/ ; https://open.fda.gov/fields/deviceevent.yaml | 2026-11-20 | Record structure; device event records carry no GMDN fields |
| openFDA download index | https://api.fda.gov/download.json | 2026-11-20 | Quarterly partitions and sizes for device event bulk files |
| openFDA Terms of Service and Data Licensing | https://open.fda.gov/terms/ ; https://open.fda.gov/license/ | 2026-11-20 | CC0 public domain dedication; GMDN content exception (licence needed for AI training) |
| openFDA UDI field definitions | https://open.fda.gov/fields/deviceudi.yaml | 2026-11-20 | UDI records carry `gmdn_terms`, which `make data` strips |
| GMDN Agency licence agreement and website terms | https://www.gmdnagency.org/licence-agreement/ ; https://www.gmdnagency.org/terms/ | 2026-11-20 | Clause 4.2.1 restricts AI use of GMDN data; reason GMDN fields are stripped |
| FDA, Download Product Code Classification Files | https://www.fda.gov/medical-devices/classify-your-medical-device/download-product-code-classification-files | 2026-11-20 | foiclass fields including device class, implant flag and life-sustain/support flag used for the device-risk table |
| FDA Website Policies | https://www.fda.gov/about-fda/about-website/website-policies | 2026-11-20 | fda.gov content is public domain unless noted |
| FDA, MDR Adverse Event Codes | https://www.fda.gov/medical-devices/mandatory-reporting-requirements-manufacturers-importers-and-device-user-facilities/mdr-adverse-event-codes | 2026-11-20 | FDA code sets harmonized with IMDRF annexes A-G, one IMDRF code per FDA code, NCIt C-codes |
| NCI EVS, FDA CDRH terminology subsets and About page | https://evs.nci.nih.gov/ftp1/FDA/CDRH/ ; https://evs.nci.nih.gov/ftp1/FDA/CDRH/About.html | 2026-11-20 | FDA code to NCIt to IMDRF code mapping file and its columns |
| NCI Thesaurus terms of use | https://evs.nci.nih.gov/ftp1/NCI_Thesaurus/ThesaurusTermsofUse.htm | 2026-11-20 | NCIt released under CC BY 4.0 |
| IMDRF, Terminologies for Categorized Adverse Event Reporting (N43), Release No. 2026 | https://www.imdrf.org/documents/terminologies-categorized-adverse-event-reporting-aer-terms-terminology-and-codes | 2026-11-20 | Annexes A-G and their release; codes used as identifiers only |
| IMDRF website terms and conditions | https://www.imdrf.org/terms-and-conditions | 2026-11-20 | Reuse of site files limited to non-commercial personal, research or internal use; reason IMDRF labels are not redistributed |

## Governance (enterprise-sandbox/governance)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| ISO catalogue, ISO/IEC 42001:2023 | https://www.iso.org/standard/42001 | 2026-11-20 | Title and publication of the standard; the control map uses identifiers only |
| ISO catalogue, ISO/IEC 42005:2025 | https://www.iso.org/standard/42005 | 2026-11-20 | Impact-assessment guidance standard exists (not certifiable); identifiers only |
| Modulos documentation, ISO/IEC 42001 clauses and annexes | https://docs.modulos.ai/frameworks/iso-42001/clauses-4-10 ; https://docs.modulos.ai/frameworks/iso-42001/annexes-a-d | 2026-11-20 | Public summary: clause structure 4-10; Annex A objectives A.2-A.10; 6.1.2, 6.1.4, 8.4 identifiers; a count of 38 controls |
| ControlCase, "What is ISO/IEC 42001:2023" | https://www.controlcase.com/what-is-iso-iec-42001-2023/ | 2026-11-20 | Public summary: 38 controls in nine objectives |
| GAICC, "ISO 42001 Annex A controls" | https://gaicc.org/blog/iso-42001-annex-a-controls/ | 2026-11-20 | Public summary: 38 controls, ten objectives across nine areas |
| Openlayer, ISO 42001 guide | https://www.openlayer.com/blog/iso-42001-ai-management-systems-guide | 2026-11-20 | Public summary giving a different count (39 controls); cited to show the disagreement |
| FDA, Quality Management System Regulation (QMSR) context in the 2016 MDR guidance preface | https://www.fda.gov/media/86420/download | 2026-11-20 | QMSR effective 2026-02-02, incorporating ISO 13485:2016 by reference (adjacent context only) |

## Enterprise sandbox (enterprise-sandbox)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| EnterpriseBench Corecraft (arXiv 2602.16179) | https://arxiv.org/abs/2602.16179 | 2026-11-20 | Prior art: simulated enterprise as an RL environment, rubric-scored |
| AgenticAI-Supervisor, "Beyond Static Evaluation" (arXiv 2607.05773) | https://arxiv.org/abs/2607.05773 | 2026-11-20 | Prior art: internal state validation against reward hacking (abstract only) |
| Agent-Diff (arXiv 2602.11224; agent-diff-bench/agent-diff, MIT) | https://arxiv.org/abs/2602.11224 | 2026-11-20 | Closest prior art: state-diff contracts over containerised enterprise API replicas |
| MCP-AgentBench (arXiv 2509.09734) | https://arxiv.org/abs/2509.09734 | 2026-11-20 | MCP tool-use testbed scored by an LLM judge (contrast) |
| tau-bench (arXiv 2406.12045) | https://arxiv.org/abs/2406.12045 | 2026-11-20 | End-state comparison described as necessary but not sufficient; pass^k |
| AgentDojo (arXiv 2406.13352) | https://arxiv.org/abs/2406.13352 | 2026-11-20 | Prompt injection through tool outputs |
| OpenEnv (openenv/OpenEnv, BSD-3-Clause; PyPI openenv 0.14.0) | https://github.com/openenv/OpenEnv | 2026-11-20 | Environment interface checked for an adapter (deferred) |
| TRL documentation v1.18.2 (OpenEnv, GRPO trainer) | https://huggingface.co/docs/trl/openenv | 2026-11-20 | `environment_factory`; random-baseline sanity check for rewards |
| Prime Intellect Verifiers (MIT) | https://github.com/PrimeIntellect-ai/verifiers | 2026-11-20 | Environment library with isolated grading (closest-tools list) |
| OpenID Connect Core 1.0 (errata set 2) | https://openid.net/specs/openid-connect-core-1_0.html | 2026-11-21 | Sandbox OIDC provider: `auth_time`, `nonce`, `prompt=login`, `max_age` |
| RFC 7636 (PKCE) and RFC 7519 (JWT) | https://www.rfc-editor.org/rfc/rfc7636.txt ; https://www.rfc-editor.org/rfc/rfc7519.txt | 2026-11-21 | PKCE S256; ID token registered claims |
| Docker Hub tags: python 3.12-slim, postgres 16-alpine, atmoz/sftp alpine; atmoz/sftp repository (MIT) | https://hub.docker.com/v2/repositories/library/python/tags/3.12-slim ; https://github.com/atmoz/sftp | 2026-11-21 | Image digests pinned in the Dockerfile and Compose file |
| PyPI metadata: FastAPI, uvicorn, httpx, PyJWT, lxml, itsdangerous, python-multipart, psycopg | https://pypi.org/pypi/fastapi/json (and the same path per package) | 2026-11-21 | Licences of the sandbox's dependencies |

## Agent harness (agent-harness)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| ReAct (arXiv 2210.03629) | https://arxiv.org/abs/2210.03629 | 2026-11-21 | The plain-code think-act-observe loop |
| AgentRx (arXiv 2602.02475; microsoft/AgentRx, MIT) | https://arxiv.org/abs/2602.02475 | 2026-11-21 | Failure taxonomy (nine categories, verbatim) and the constraint-check-then-label order |
| MAST (arXiv 2503.13657) | https://arxiv.org/abs/2503.13657 | 2026-11-21 | Related multi-agent failure taxonomy (not used for labels) |
| HarnessFix (arXiv 2606.06324) | https://arxiv.org/abs/2606.06324 | 2026-11-21 | Prior art for trace-driven harness repairs |
| Hines et al., spotlighting (arXiv 2403.14720) | https://arxiv.org/abs/2403.14720 | 2026-11-21 | Delimiting untrusted tool output (harness v1) |
| Strumbelj and Kononenko (2010), JMLR 11 | https://jmlr.org/papers/v11/strumbelj10a.html | 2026-11-21 | Sampled Shapley values for the context P&L |
| ContextCite (arXiv 2409.00729) | https://arxiv.org/abs/2409.00729 | 2026-11-21 | Prior art for context attribution |
| OpenTelemetry GenAI semantic conventions, semantic-conventions-genai at commit 9f72b7f2ad759d49e61304dc4649ce2e68d29716 | https://github.com/open-telemetry/semantic-conventions-genai | 2026-11-21 | Span names and attributes for chat, tool and agent spans |
| Podman 3.4.4 `podman run` | https://docs.podman.io/en/v3.4.4/markdown/podman-run.1.html | 2026-11-21 | Container lock flags for the sandbox |
| Ollama OpenAI compatibility | https://docs.ollama.com/api/openai-compatibility | 2026-11-21 | OpenAI-format fields behind the gateway |
| LangGraph, OpenAI Agents SDK, smolagents (closest tools) | https://github.com/langchain-ai/langgraph ; https://github.com/openai/openai-agents-python ; https://github.com/huggingface/smolagents | 2026-11-21 | Licences and overlap |
| LiteLLM advisory GHSA-5mg7-485q-xm76 and project post | https://github.com/advisories/GHSA-5mg7-485q-xm76 ; https://docs.litellm.ai/blog/security-update-march-2026 | 2026-11-21 | 2026-03-24 supply-chain incident (versions 1.82.7 and 1.82.8) |

## Voice intake (voice-intake)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| faster-whisper (MIT) and CTranslate2 (MIT) | https://github.com/SYSTRAN/faster-whisper | 2026-11-21 | CPU speech-to-text with word timestamps |
| Systran faster-whisper small.en and base.en model cards (MIT) | https://huggingface.co/Systran/faster-whisper-small.en | 2026-11-21 | Pinned model revisions and checksums |
| Whisper paper (arXiv 2212.04356) | https://arxiv.org/abs/2212.04356 | 2026-11-21 | Text normalisation before WER |
| Piper (OHF-Voice/piper1-gpl, GPL-3.0) and rhasspy/piper-voices | https://github.com/OHF-Voice/piper1-gpl ; https://huggingface.co/rhasspy/piper-voices | 2026-11-21 | Offline TTS; public-domain-trained voices pinned by revision |
| GNU GPL v3 section 13 | https://www.gnu.org/licenses/gpl-3.0.en.html | 2026-11-21 | GPLv3 and AGPLv3 combination |
| Lessac Blizzard 2013 licence | https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html | 2026-11-21 | Research-only voice data, excluded |
| jiwer documentation | https://jitsi.github.io/jiwer/usage/ | 2026-11-21 | WER definition |
| Earnings-21 (arXiv 2104.11348) | https://arxiv.org/abs/2104.11348 | 2026-11-21 | Entity accuracy reported apart from WER |
| FDA, UDI Basics | https://www.fda.gov/medical-devices/unique-device-identification-system-udi-system/udi-basics | 2026-11-21 | Device and production identifiers (read-back) |
| Pipecat, LiveKit Agents (closest tools) | https://github.com/pipecat-ai/pipecat ; https://github.com/livekit/agents | 2026-11-21 | Licences and local-run requirements |

## Release gate (release-gate)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Dror et al. (2018), ACL P18-1128 | https://aclanthology.org/P18-1128/ | 2026-11-21 | Paired significance tests on the same items |
| Johari et al., "Always Valid Inference" (arXiv 1512.04922); Howard et al. (arXiv 1810.08240) | https://arxiv.org/abs/1512.04922 ; https://arxiv.org/abs/1810.08240 | 2026-11-21 | Continuous monitoring without inflating type I error (canary) |
| Google SRE book and workbook on SLOs | https://sre.google/sre-book/service-level-objectives/ ; https://sre.google/workbook/implementing-slos/ | 2026-11-21 | SLI, SLO and error budget |
| GitHub Docs: composite action metadata | https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax | 2026-11-21 | `action.yml` format |
| promptfoo, DeepEval, Argo Rollouts, Flagger, MLflow Model Registry, SLSA v1.2 provenance (closest tools and prior art) | https://www.promptfoo.dev/docs/integrations/github-action/ ; https://deepeval.com/docs/evaluation-unit-testing-in-ci-cd ; https://argo-rollouts.readthedocs.io/en/stable/features/analysis/ ; https://fluxcd.io/flagger/usage/deployment-strategies/ ; https://mlflow.org/docs/latest/ml/model-registry/ ; https://slsa.dev/spec/v1.2/build-provenance | 2026-11-21 | Overlap statements in the release-gate README |
| GitHub CLI `gh pr create` manual | https://cli.github.com/manual/gh_pr_create | 2026-11-21 | Drafted demo pull request commands |

## Product (product)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Veeva Vault QMS product page (closest tool class) | https://www.veeva.com/products/vault-qms/ | 2026-11-22 | Commercial QMS handling complaints with other quality processes; AI agent prototypes for complaint intake |
| AWS, S3 Object Lock (Amazon S3 user guide) | https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html | 2026-11-22 | Compliance-mode retention: a locked object version cannot be overwritten or deleted; the production mapping of the write-once store, not deployed |
| Playwright for Python on PyPI, 1.65.2 | https://pypi.org/pypi/playwright/1.65.2/json | 2026-11-22 | Apache-2.0; scripted browser walk through the Workbench |
| asciinema on PyPI, 2.4.0 | https://pypi.org/pypi/asciinema/json | 2026-11-22 | GPLv3 or later; terminal recordings; a tool, not bundled |

## Dropped or not matching

- OpenTelemetry GenAI pages on opentelemetry.io (https://opentelemetry.io/docs/specs/semconv/gen-ai/): now say the conventions moved; replaced by the pinned repository commit above.
- https://docs.ollama.com/api/show: HTTP 404.
- ISO online browsing preview for ISO/IEC 42001: did not load the right standard; the table of contents was not checked.
- Emergo by UL article of 2026-10-27 is mainly about EUDAMED, not AEMS; it is cited only for its AEMS section.
- FDA 2016 MDR guidance: says nothing about class III devices being reportable as such; no such claim is made here.
- eMDR implementation package page says to read a "ReadMeFirst" file that is not in the downloaded package.
- MADE dataset on Hugging Face (https://huggingface.co/datasets/ragarwal/MADE-Multilabel-Benchmark): gated, anonymous download refused; not used (see DECISIONS.md).
- Reuse terms of the NCI EVS CDRH subset files and of the IMDRF annex files: not verified.
- arXiv 2607.05773 resolves but does not match the expected description ("enterprise API emulation" and a reduction figure): its abstract says neither; cited only for state validation against reward hacking, with no number.
- SLSA provenance v1.0 is retired; v1.2 is cited instead.
- Castro, Gomez and Tejada (2009) and Strumbelj and Kononenko (2014): bibliographic records confirmed, abstracts not opened (publisher pages refused); Strumbelj and Kononenko (2010, JMLR) is cited instead.
- MAST and HarnessFix repositories: no licence file; their code is not used.
- FDA eSubmitter (https://www.fda.gov/industry/fda-esubmitter): fda.gov refused automated fetches on 2026-11-22 (HTTP 404 on every page, including the home page); not cited.
