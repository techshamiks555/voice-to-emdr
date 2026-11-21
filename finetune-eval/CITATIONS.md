# Citations: finetune-eval

Every source below was opened during the build (dates UTC). The root `CITATIONS.md` indexes all sources across modules; the agreement statistics (Gwet, Krippendorff) are listed there under loopkit.

## Judges and preference data

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena" (arXiv 2306.05685) | https://arxiv.org/abs/2306.05685 | 2026-11-21 | Pairwise judging setup, position and verbosity biases, order swap |
| lmsys/mt_bench_human_judgments (CC BY 4.0), Hugging Face, revision f7d2896d2cc5d80f8b55c2bbc722613555233c25 | https://huggingface.co/datasets/lmsys/mt_bench_human_judgments | 2026-11-21 | Human pairwise votes (`human` split) and published GPT-4 verdicts (`gpt4_pair` split); files pinned by SHA-256 in `mtbench.py` |
| FastChat llm_judge (Apache-2.0) | https://github.com/lm-sys/FastChat | 2026-11-21 | MT-Bench question set and judge tooling (structure only; no prompt text copied) |
| Norman et al., "Reliability without Validity" (arXiv 2606.19544) | https://arxiv.org/abs/2606.19544 | 2026-11-21 | Large evaluation of LLM judges on agreement, consistency and bias |
| Kohli, "Nine Judges, Two Effective Votes" (arXiv 2605.29800) | https://arxiv.org/abs/2605.29800 | 2026-11-21 | Correlated judge errors: why judge-to-judge error correlation is reported |
| Yang et al., "When the Judge Changes, So Does the Measurement" (arXiv 2607.08535) | https://arxiv.org/abs/2607.08535 | 2026-11-21 | Judge upgrades are not interchangeable: why every judge is pinned by digest |
| Li, "Who Drifted: the System or the Judge?" (arXiv 2606.15474) | https://arxiv.org/abs/2606.15474 | 2026-11-21 | Anytime-valid drift attribution with a human anchor set (design for drift monitoring, not run) |
| Zhang et al., "From Lists to Emojis: How Format Bias Affects Model Alignment" (arXiv 2409.11704) | https://arxiv.org/abs/2409.11704 | 2026-11-21 | Format-bias probes in the preference audit |
| Singhal et al., "A Long Way to Go: Investigating Length Correlations in RLHF" (arXiv 2310.03716) | https://arxiv.org/abs/2310.03716 | 2026-11-21 | Length-bias probe in the preference audit |
| Holland et al., "The Dataset Nutrition Label" (arXiv 1805.03677) | https://arxiv.org/abs/1805.03677 | 2026-11-21 | Shape of the audit card published with the preference data |

## Training methods (scripts in `train/`, not run in this build)

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Hu et al., LoRA (arXiv 2106.09685) | https://arxiv.org/abs/2106.09685 | 2026-11-21 | Low-rank adapters |
| Dettmers et al., QLoRA (arXiv 2305.14314) | https://arxiv.org/abs/2305.14314 | 2026-11-21 | 4-bit base with LoRA adapters (SFT script) |
| Ouyang et al., InstructGPT (arXiv 2203.02155) | https://arxiv.org/abs/2203.02155 | 2026-11-21 | Reward model on pairwise comparisons |
| Rafailov et al., DPO (arXiv 2305.18290) | https://arxiv.org/abs/2305.18290 | 2026-11-21 | Preference optimisation without a separate reward model |
| Shao et al., DeepSeekMath (arXiv 2402.03300) | https://arxiv.org/abs/2402.03300 | 2026-11-21 | Group Relative Policy Optimization (GRPO) |
| Casademunt et al., Concept Ablation Fine-Tuning (arXiv 2507.16795) | https://arxiv.org/abs/2507.16795 | 2026-11-21 | Finding concept directions by PCA of activation differences and ablating them during fine-tuning |
| TRL documentation and source v1.18.2 (Apache-2.0) | https://huggingface.co/docs/trl/dpo_trainer | 2026-11-21 | Trainer and config signatures used by the scripts |
| Qwen/Qwen2.5-1.5B-Instruct model card (Apache-2.0), revision 989aa7980e4cf806f80c7fef2b1adb7bc71aa306 | https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct | 2026-11-21 | Base model for the training scripts |
| HuggingFaceTB/SmolLM2 model cards (Apache-2.0) | https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct | 2026-11-21 | Small model family used for CPU smoke tests |

## Serving and coding

| Source | URL | Opened | Supports |
| --- | --- | --- | --- |
| Ollama structured outputs and API docs (MIT) | https://docs.ollama.com/capabilities/structured-outputs | 2026-11-21 | Schema-constrained decoding through `format`, used for the structured serving configurations |
| Kwon et al., PagedAttention / vLLM (arXiv 2309.06180); vLLM docs v0.34.0 | https://arxiv.org/abs/2309.06180 ; https://docs.vllm.ai/en/v0.34.0/features/automatic_prefix_caching/ | 2026-11-21 | GPU serving engine considered; not run (no working GPU in this build) |
| Zheng et al., SGLang (arXiv 2312.07104) | https://arxiv.org/abs/2312.07104 | 2026-11-21 | Alternative GPU serving engine; not run |
| Leviathan et al., speculative decoding (arXiv 2211.17192) | https://arxiv.org/abs/2211.17192 | 2026-11-21 | Serving technique considered for GPU runs; not run |
| Agarwal et al., MADE (arXiv 2604.15203) | https://arxiv.org/abs/2604.15203 | 2026-11-21 | Medical-device adverse-event coding benchmark; its dataset is gated, so silver labels from openFDA are used instead (DECISIONS.md) |
