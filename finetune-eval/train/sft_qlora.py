"""QLoRA supervised fine-tuning for IMDRF coding (TRL 1.18.2 SFTTrainer).

Usage on a CUDA machine:  python train/sft_qlora.py
CPU smoke test (tiny model, two steps, no 4-bit):  python train/sft_qlora.py --smoke
Trains only on the 2023 training partitions (data/train/sft.jsonl, built by
`fe-eval training-data`).
"""

from __future__ import annotations

import argparse

from common import BASE_MODEL, BASE_REVISION, DATA, OUT, SEED, SMOKE_MODEL, write_run_card


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    model_id = SMOKE_MODEL if args.smoke else BASE_MODEL
    revision = None if args.smoke else BASE_REVISION
    quant = (
        None
        if args.smoke
        else BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
    )
    model = AutoModelForCausalLM.from_pretrained(
        model_id, revision=revision, quantization_config=quant
    )
    data = load_dataset("json", data_files=str(DATA / "sft.jsonl"), split="train")
    if args.smoke:
        data = data.select(range(8))
    out = OUT / ("sft-smoke" if args.smoke else "sft")
    cfg = SFTConfig(
        output_dir=str(out),
        seed=SEED,
        max_length=1024,
        assistant_only_loss=False,
        completion_only_loss=None,
        per_device_train_batch_size=1 if args.smoke else 4,
        gradient_accumulation_steps=1 if args.smoke else 4,
        max_steps=2 if args.smoke else -1,
        num_train_epochs=1,
        learning_rate=2e-4,
        logging_steps=1,
        save_strategy="no",
        report_to=[],
        bf16=not args.smoke,
    )
    lora = LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM", target_modules="all-linear"
    )
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=data, peft_config=lora)
    trainer.train()
    trainer.save_model(str(out))
    write_run_card(
        out,
        {
            "model": model_id,
            "revision": revision,
            "kind": "sft-qlora",
            "lora": lora.to_dict(),
            "args": cfg.to_dict(),
        },
    )


if __name__ == "__main__":
    main()
