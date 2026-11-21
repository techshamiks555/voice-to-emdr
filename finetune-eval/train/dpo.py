"""DPO on audited preference pairs (TRL 1.18.2 DPOTrainer), starting from the SFT adapter.

Usage: python train/dpo.py [--smoke]. Pairs come from data/train/dpo.jsonl (prompt,
chosen, rejected), built by `fe-eval training-data` and audited by `fe-eval prefaudit`.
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
    from transformers import AutoModelForCausalLM
    from trl import DPOConfig, DPOTrainer

    model_id = SMOKE_MODEL if args.smoke else BASE_MODEL
    revision = None if args.smoke else BASE_REVISION
    model = AutoModelForCausalLM.from_pretrained(model_id, revision=revision)
    data = load_dataset("json", data_files=str(DATA / "dpo.jsonl"), split="train")
    data = data.remove_columns(
        [c for c in data.column_names if c not in ("prompt", "chosen", "rejected")]
    )
    if args.smoke:
        data = data.select(range(8))
    out = OUT / ("dpo-smoke" if args.smoke else "dpo")
    cfg = DPOConfig(
        output_dir=str(out),
        seed=SEED,
        beta=0.1,
        max_length=1024,
        per_device_train_batch_size=1 if args.smoke else 2,
        max_steps=2 if args.smoke else -1,
        num_train_epochs=1,
        learning_rate=5e-6,
        logging_steps=1,
        save_strategy="no",
        report_to=[],
        bf16=not args.smoke,  # bf16 needs a GPU; the CPU smoke test runs in fp32
    )
    lora = LoraConfig(r=16, lora_alpha=32, task_type="CAUSAL_LM", target_modules="all-linear")
    trainer = DPOTrainer(model=model, args=cfg, train_dataset=data, peft_config=lora)
    trainer.train()
    trainer.save_model(str(out))
    write_run_card(
        out, {"model": model_id, "revision": revision, "kind": "dpo", "args": cfg.to_dict()}
    )


if __name__ == "__main__":
    main()
