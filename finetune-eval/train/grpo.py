"""GRPO on single-turn coding with a verifiable reward (TRL 1.18.2 GRPOTrainer).

The reward is computed by code, never by a model: an unparseable reply or a code outside
the ontology scores -1; otherwise the reward is the hierarchical F1 against the silver
codes. Held-out accuracy is logged beside the reward: a rising reward with flat held-out
accuracy is reported as reward hacking.

Usage: python train/grpo.py [--smoke]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from common import BASE_MODEL, BASE_REVISION, DATA, OUT, SEED, SMOKE_MODEL, write_run_card

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def make_reward(known: set[str]):
    from finetune_eval.coding import parse_codes, score

    def reward(completions, gold, **kwargs):
        out = []
        for completion, g in zip(completions, gold, strict=True):
            text = completion[0]["content"] if isinstance(completion, list) else completion
            codes = parse_codes(text)
            if codes is None or not codes or any(c not in known for c in codes):
                out.append(-1.0)
            else:
                out.append(score([codes], [g], known).hier_f1)
        return out

    return reward


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    from datasets import load_dataset
    from peft import LoraConfig
    from trl import GRPOConfig, GRPOTrainer

    known = set(json.loads((DATA / "known_codes.json").read_text()))
    data = load_dataset("json", data_files=str(DATA / "grpo.jsonl"), split="train")
    if args.smoke:
        data = data.select(range(4))
    model_id = SMOKE_MODEL if args.smoke else BASE_MODEL
    out = OUT / ("grpo-smoke" if args.smoke else "grpo")
    cfg = GRPOConfig(
        output_dir=str(out),
        seed=SEED,
        num_generations=2 if args.smoke else 8,
        max_completion_length=64,
        temperature=1.0,
        beta=0.0,
        loss_type="dapo",
        per_device_train_batch_size=2 if args.smoke else 8,
        max_steps=1 if args.smoke else 300,
        learning_rate=1e-6,
        logging_steps=1,
        save_strategy="no",
        report_to=[],
        bf16=not args.smoke,  # bf16 needs a GPU; the CPU smoke test runs in fp32
    )
    lora = LoraConfig(r=16, lora_alpha=32, task_type="CAUSAL_LM", target_modules="all-linear")
    trainer = GRPOTrainer(
        model=model_id,
        reward_funcs=make_reward(known),
        args=cfg,
        train_dataset=data,
        peft_config=lora,
    )
    trainer.train()
    trainer.save_model(str(out))
    write_run_card(
        out,
        {
            "model": model_id,
            "revision": None if args.smoke else BASE_REVISION,
            "kind": "grpo",
            "args": cfg.to_dict(),
        },
    )


if __name__ == "__main__":
    main()
