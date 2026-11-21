# MT-Bench human judgments (redistributed)

The two Parquet files here are unmodified copies from the Hugging Face dataset
`lmsys/mt_bench_human_judgments` (revision f7d2896d2cc5d80f8b55c2bbc722613555233c25),
licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Source:
https://huggingface.co/datasets/lmsys/mt_bench_human_judgments

Attribution: Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena",
arXiv 2306.05685.

| File | SHA-256 |
| --- | --- |
| human-00000-of-00001-25f4910818759289.parquet | 4877bc46a40929f4082c3c79593700fb897b1d6c7f4c473032694a01322f5769 |
| gpt4_pair-00000-of-00001-c0b431264a82ddc0.parquet | 57068327ffb5f8fddb15fedbbfe40b26fe862da2326331e5cf64a42320a00e71 |

`fe-eval` checks both files against these pins before use. They are committed so the judge
rows regenerate offline (`fe-eval ledger`).
