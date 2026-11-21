"""Bradley-Terry reward model on the audited pairs (TRL 1.18.2 RewardTrainer), for best-of-n.

Usage: python train/reward_model.py [--smoke]
"""

from __future__ import annotations

import argparse

from common import BASE_MODEL, BASE_REVISION, DATA, OUT, SEED, SMOKE_MODEL, write_run_card


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    from datasets import load_dataset
    from peft import LoraConfig
    from trl import RewardConfig, RewardTrainer

    model_id = SMOKE_MODEL if args.smoke else BASE_MODEL
    data = load_dataset("json", data_files=str(DATA / "dpo.jsonl"), split="train")
    data = data.remove_columns(
        [c for c in data.column_names if c not in ("prompt", "chosen", "rejected")]
    )
    if args.smoke:
        data = data.select(range(8))
    out = OUT / ("reward-smoke" if args.smoke else "reward")
    cfg = RewardConfig(
        output_dir=str(out),
        seed=SEED,
        max_length=1024,
        per_device_train_batch_size=1 if args.smoke else 4,
        max_steps=2 if args.smoke else -1,
        num_train_epochs=1,
        logging_steps=1,
        save_strategy="no",
        report_to=[],
        bf16=not args.smoke,  # bf16 needs a GPU; the CPU smoke test runs in fp32
    )
    lora = LoraConfig(r=16, lora_alpha=32, task_type="SEQ_CLS", target_modules="all-linear")
    trainer = RewardTrainer(model=model_id, args=cfg, train_dataset=data, peft_config=lora)
    trainer.train()
    trainer.save_model(str(out))
    write_run_card(
        out,
        {
            "model": model_id,
            "revision": None if args.smoke else BASE_REVISION,
            "kind": "reward-bt",
            "args": cfg.to_dict(),
        },
    )


if __name__ == "__main__":
    main()
