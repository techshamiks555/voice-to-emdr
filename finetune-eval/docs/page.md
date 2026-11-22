# Fine-Tune and Eval

## Status

Runnable, 2026-11-22. Evaluation and serving reports regenerate offline; training scripts are written and smoke-tested, not run (no CUDA GPU in this build). Part of the Voice-to-eMDR demonstration: not a medical device; nothing is sent to any regulator.

## Claim

As a pairwise judge, qwen3:4b agreed with MT-Bench human votes at Krippendorff's alpha 0.3791 [0.2165, 0.5241] (FE-L007), run 2026-11-21 with qwen3:4b pinned by digest at temperature zero.

## Demo

`demo/demo.cast` (asciinema), recorded from `demo/demo.sh`: judge items replayed from the committed cache for both judge families with their verdicts checked against the raw file, then the coding and serving report rebuilt from the raw files.

## Run it

```bash
uv sync
uv run fe-eval ledger
uv run fe-eval replay-judge --judge qwen3-4b --items 2
uv run pytest -q
```

## How it works

Judge validation on a stratified, seeded MT-Bench sample: each pinned judge sees both answer orders, three runs at temperature zero, scored with Gwet's AC2 and Krippendorff's alpha against human votes, with position, length and format probes. A preference-data audit before any DPO run. A coding eval on scrubbed openFDA reports with silver IMDRF codes and twenty retrieved candidates, where every served configuration is scored before its latency is reported. Training scripts (QLoRA SFT, reward model, DPO, GRPO, CAFT) for a GPU.

## Evals, serving and agents

Evals: qwen3:4b as judge AC2 0.3833 [0.2299, 0.5337] (FE-L006) and alpha 0.3791 [0.2165, 0.5241] (FE-L007); llama3.2:3b AC2 0.4496 [0.3222, 0.5711] (FE-L001); GPT-4's published verdicts AC2 0.5408 [0.402, 0.6738] (FE-L014). Coding with structured output: qwen3:4b hierarchical micro-F1 0.3622 [0.2597, 0.4611] (FE-L123), a paired gain over retrieval top-1 of 0.1122 [0.0286, 0.2] (FE-L126); qwen3:8b 0.4473 [0.3319, 0.5625] (FE-L130), gain 0.0943 [-0.0071, 0.1971] (FE-L133). Serving: qwen3:4b structured p50 990.3 ms per report on the laptop CPU (FE-L127); qwen3:8b p50 2665.6 ms (FE-L134). Agents: none run here; GRPO on the coding task is scripted for a GPU.

## Built on

MT-Bench human judgments (CC BY 4.0); openFDA device reports (public domain); IMDRF code identifiers from ontology-studio release 0.1.0; Gwet's AC2, Krippendorff's alpha; LoRA, QLoRA, DPO, GRPO, concept ablation fine-tuning; TRL. Closest tool: FastChat's llm_judge (same position-swap idea); this module adds chance-corrected agreement with intervals, the preference audit and speed tied to quality on a domain task.

## Evidence ledger

`ledger/ledger.jsonl`: FE-L001 to FE-L014 (judges), FE-L100 to FE-L136 (coding and serving), FE-L200 and FE-L201 (CAFT precondition), FE-L300 to FE-L325 (preference audits).

## What went wrong

The first long coding job failed in a second on a data path once the module had its own data folder; fixed and rerun. qwen3:4b in free-form mode never produced parseable JSON (FE-L116): it reasons in prose and hits the token cap, which is why structured output is used. The llama3.2:3b structured run was interrupted by a machine outage; its latency rows mix two sessions and are not compared.

## Skills shown

LLM-as-judge, evaluation frameworks, rubrics, structured output.

Scripted, not run (no GPU in this build): parameter-efficient fine-tuning, preference optimization, GRPO, concept ablation fine-tuning (the CAFT precondition check did run).

## Links

- Umbrella folder: https://github.com/techshamiks555/voice-to-emdr/tree/main/finetune-eval
- Demo recording: https://github.com/techshamiks555/voice-to-emdr/blob/main/finetune-eval/demo/demo.cast
