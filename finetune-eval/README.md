# Fine-Tune and Eval (`finetune-eval/`)

**Status: Runnable** (last updated 2026-11-22). Evaluation and serving reports regenerate offline from committed raw files and caches; the training scripts are written and smoke-tested but not run (no CUDA GPU in this build).

**Claim:** As a pairwise judge, qwen3:4b agreed with MT-Bench human votes at Krippendorff's alpha 0.3791 [0.2165, 0.5241] (FE-L007), run 2026-11-21 with qwen3:4b pinned by digest at temperature zero.

Validate small local LLM judges against human labels before trusting them, audit preference data before any DPO run, and score each serving configuration for IMDRF device-problem coding on quality before reporting its speed. Training scripts (QLoRA SFT, reward model, DPO, GRPO, concept ablation fine-tuning) are written and smoke-tested on CPU only; no training result exists in this build. This is part of a demonstration: it is not a medical device, and nothing is sent to any regulator.

## Run it

From this folder, on a machine with `uv` (Python 3.12 is fetched by uv if missing). No model server, key, network or data download is needed after `uv sync`.

<!-- quickstart:start -->
```bash
uv sync
uv run fe-eval ledger
uv run fe-eval replay-judge --judge qwen3-4b --items 2
uv run pytest -q
```
<!-- quickstart:end -->

`demo/demo.cast` (asciinema) was recorded from `demo/demo.sh`: judge items replayed from the cache for both judge families, then the coding and serving report rebuilt from the raw files. `fe-eval ledger` recomputes every row in `ledger/ledger.jsonl` from the raw files under `ledger/raw/` and the pinned artifacts under `artifacts/`. `fe-eval replay-judge` re-runs judge items with every reply served from the committed cache and checks the verdicts against the raw file. New runs need Ollama with the pinned models (`fe-eval judge-run`, `fe-eval coding-run`) and, for coding, the openFDA partitions from `make data` in the umbrella. The training scripts under `train/` need a CUDA GPU (see `train/requirements-gpu.txt` and `reports/train-smoke.md`).

## How it works

- **Judge validation.** A seeded sample of MT-Bench human pairwise judgments (CC BY 4.0), stratified by turn and by the human majority verdict: ninety items. Each judge is pinned by digest, sees every item in both answer orders (a verdict that flips with the order counts as a tie) and runs three times at temperature zero. Agreement with the human votes is Gwet's AC2 (quadratic weights) and Krippendorff's alpha (ordinal) with unit-bootstrap intervals; position, length and format probes and the error correlation between the two judge families come from the same runs. GPT-4's published verdicts on the same items are a reference, not ground truth.
- **Preference audit.** Length, position, list and affirmative-opening asymmetries, near-duplicates and refusal skew, with Wilson intervals for shares, on the MT-Bench human pairs and on the coding preference pairs built for DPO.
- **Coding eval and serving configurations.** openFDA device reports from the 2025 Q1 partition (public domain; narratives scrubbed, GMDN fields stripped), silver gold codes (the reports' FDA device-problem terms mapped to IMDRF Annex A codes) and twenty candidates per report from ontology-studio's hybrid code suggestion, read from a pinned artifact. A served model picks one to three codes. Scores: exact and hierarchical micro-F1 against the silver codes, the invalid-code share and the candidate ceiling; each configuration's latency is reported only beside its quality.
- **Training (not run).** QLoRA SFT, a reward model, DPO and GRPO with TRL on Qwen2.5-1.5B-Instruct, trained only on the 2023 period; CAFT against a manufacturer-identity shortcut, after a check that manufacturer identity predicts codes at all.

See [docs/design.md](docs/design.md) for budgets, rejected alternatives and risks.

## Evals, serving and agents

**Evals.**

- Judges against MT-Bench human votes on the ninety items, first run (agreement is computed over the individual human votes on those items, 141 of them, so the rows' n is the vote count): qwen3:4b reached AC2 0.3833 [0.2299, 0.5337] (FE-L006) and alpha 0.3791 [0.2165, 0.5241] (FE-L007); llama3.2:3b reached AC2 0.4496 [0.3222, 0.5711] (FE-L001) and alpha 0.2186 [0.0643, 0.3576] (FE-L002). The two coefficients rank the judges differently and the difference in exact agreement with the human majority, llama3.2:3b minus qwen3:4b, is -0.0889 [-0.2222, 0.0444] (FE-L013), so neither judge is claimed better. For reference, GPT-4's published verdicts on the same items reach AC2 0.5408 [0.402, 0.6738] (FE-L014).
- Biases: llama3.2:3b's verdict flips with the answer order in 0.6926 [0.637, 0.7481] of item runs (FE-L003), qwen3:4b's in 0.3556 [0.3, 0.4148] (FE-L008). qwen3:4b picks the longer answer in 0.8148 [0.7037, 0.9074] of decided verdicts (FE-L010), where the human majority on the same items does so in 0.6667 [0.5439, 0.7895] (FE-L011). Verdicts were identical across the three temperature-0 runs for 0.9778 [0.922, 0.9973] of items for qwen3:4b (FE-L009) and 0.9444 [0.8751, 0.9817] for llama3.2:3b (FE-L004). The judges' errors correlate at 0.208 [0.0051, 0.4108] (FE-L012).
- Preference audit, MT-Bench human pairs: the chosen answer is the longer one in 0.6936 [0.6755, 0.7112] of pairs (FE-L300) and is shown first in 0.5021 [0.4828, 0.5214] (FE-L301), so there is a length skew and no position skew; refusal skew is -0.0023 [-0.0089, 0.0043] (FE-L305), no effect. The coding preference pairs are near-duplicates in 0.9511 [0.9376, 0.9646] of cases (FE-L324): chosen and rejected differ only in the codes, which the audit reports as found.
- CAFT precondition: in the 2023 training period, manufacturer identity alone predicts the top code in 0.3553 [0.3392, 0.3717] of held-out reports (FE-L200), 0.264 [0.2455, 0.2828] above the most frequent code (FE-L201), so the shortcut CAFT would ablate exists.

- Coding eval, 2025 Q1 test reports with silver codes, run 2026-11-21 on the laptop CPU through Ollama, 60 reports per configuration (40 for the 8B model), temperature zero. The retrieval top-1 baseline (the first of the twenty candidates) reaches hierarchical micro-F1 0.1693 [0.1332, 0.2052] over all 299 test reports (FE-L100), and the silver code is among the twenty candidates for 0.238 [0.1965, 0.2798] of the 395 gold codes (FE-L101, a cluster bootstrap over reports), the exact-match ceiling for anything that picks from them. Structured output (the candidate codes as a JSON enum): qwen3:4b 0.3622 [0.2597, 0.4611] hierarchical and 0.2235 [0.1453, 0.3027] exact (FE-L123, FE-L124), a paired gain over retrieval top-1 on the same reports of 0.1122 [0.0286, 0.2] (FE-L126); qwen3:8b on its 40 reports 0.4473 [0.3319, 0.5625] hierarchical (FE-L130), gain 0.0943 [-0.0071, 0.1971] (FE-L133), an interval that includes zero; llama3.2:3b 0.2913 [0.2053, 0.3755] (FE-L109), gain 0.0413 [-0.0459, 0.1328] (FE-L112), also including zero. No structured run produced an invalid code: upper bounds 0.0188 over 158 predicted codes for llama3.2:3b (FE-L111), 0.0264 over 112 for qwen3:4b (FE-L125) and 0.0387 over 76 for qwen3:8b (FE-L132). Free-form output: llama3.2:3b 0.296 [0.2092, 0.3805] (FE-L102) with 0.0065 [0.0, 0.0204] invalid codes (FE-L104); qwen3:4b 0.0 (FE-L116), because with thinking off it still reasons in prose and hits the 60-token limit before any JSON, in every report.
- Serving, each figure beside its quality above (Ollama on CPU, one request at a time, prompt processing included): qwen3:4b structured p50 990.3 ms and p95 1292.07 ms per report (FE-L127, FE-L128), about 1190.335 [981.2821, 1493.0403] model seconds per thousand reports (FE-L129); qwen3:8b structured p50 2665.6 ms, p95 4650.86 ms (FE-L134, FE-L135); llama3.2:3b free p50 640.55 ms (FE-L106), the fastest configuration and the second worst scorer. The llama3.2:3b structured latency rows (FE-L113, FE-L114) mix a session interrupted when the machine went down with the resumed one and are not used for comparison. Among these configurations, qwen3:4b with structured output is the one to serve on this hardware: the only paired gain over retrieval whose interval excludes zero, at about a second per report. The 8B model may code better; its interval overlaps and no paired difference between the two models was computed.

**Agents.** No agent runs here. GRPO on the coding task (reward computed by code, against held-out accuracy) is scripted for a GPU and not run.

## Built on

- Data: MT-Bench human judgments (`lmsys/mt_bench_human_judgments`, CC BY 4.0, committed unmodified under `artifacts/mtbench/` with a notice and pins); openFDA device event partitions (public domain) through mdrkit's data pipeline; IMDRF code identifiers from ontology-studio release 0.1.0 (identifiers only, no labels). The bundled outputs are the raw judge, audit, CAFT and coding files under `ledger/raw/` with run date, pinned snapshot, config hash, hardware and commit, and the compacted model caches under `cache/`.
- Models: qwen3:4b and qwen3:8b (Apache-2.0) and llama3.2:3b (Llama 3.2 Community License), served by Ollama and pinned by digest; built with Llama. Training scripts target Qwen2.5-1.5B-Instruct (Apache-2.0, pinned revision) with TRL 1.18.2 (Apache-2.0).
- Methods: MT-Bench and LLM-as-judge biases (Zheng et al. 2023); Gwet's AC2 and Krippendorff's alpha (see loopkit's citations); judge reliability and correlated judge errors (Norman et al. 2026, Kohli 2026); length and format bias in preference data (Singhal et al. 2023, Zhang et al. 2024); LoRA, QLoRA, InstructGPT reward models, DPO, GRPO (DeepSeekMath) and concept ablation fine-tuning (Casademunt et al. 2025). Sources and dates are in [CITATIONS.md](CITATIONS.md).
- Closest existing tools and the overlap: FastChat's `llm_judge` (Apache-2.0) runs MT-Bench judging with the same position-swap idea; this module overlaps on judging and scoring, and differs in reporting chance-corrected agreement with intervals against human votes, in its preference-data audit, and in tying each serving configuration's speed to its quality on a domain task. The MADE benchmark (Agarwal et al. 2026) targets the same coding task with expert labels; its data is gated, so silver labels are used here.

## Evidence ledger

All rows are in [ledger/ledger.jsonl](ledger/ledger.jsonl), regenerated by `fe-eval ledger`.

| Rows | What |
| --- | --- |
| FE-L001 to FE-L014 | Judge validation: agreement, biases, dependence, GPT-4 reference |
| FE-L100 to FE-L136 | Coding eval: retrieval baseline, candidate ceiling, and per configuration quality, invalid codes, paired gain, latency |
| FE-L200, FE-L201 | CAFT precondition: manufacturer-identity signal in the training period |
| FE-L300 to FE-L325 | Preference audits |

## What went wrong

Every coding run in the first long job failed in a second: once the module had its own `data/` folder (for MT-Bench), the data lookup stopped searching the shared folder where the openFDA partitions live. Data files are now found in either place, and the runs were redone. Before that, three training scripts failed their CPU smoke test because TRL's configs default to bf16; they now enable bf16 only off the smoke path. Two more things to know when reading the coding rows: qwen3:4b in free-form mode returned no parseable JSON in any report (it reasons in prose with thinking disabled and the 60-token cap cuts it off; FE-L116), which is the case for structured output here, not a model failure to hide; and the llama3.2:3b structured run was interrupted when the machine went down, so its latency rows (FE-L113, FE-L114) mix two sessions and are reported but not compared.

## Skills shown

LLM-as-judge, evaluation frameworks, rubrics, structured output.

Scripted, not run (no GPU in this build): parameter-efficient fine-tuning, preference optimization, GRPO, concept ablation fine-tuning (the CAFT precondition check did run).

---

Built with AI coding agents under my direction and review. I set the design, the evaluation method and the acceptance checks, and I answer for every published number.

Licence: AGPL-3.0-or-later (see [LICENSE](LICENSE)).
