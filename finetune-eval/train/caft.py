"""Concept ablation fine-tuning (CAFT) against a manufacturer-identity shortcut.

Follows the method of Casademunt et al. (arXiv 2507.16795): find latent directions for an
unwanted concept without data from the target distribution, then project activations onto
their orthogonal complement during fine-tuning.

1. `directions`: run the base model and the SFT adapter on training prompts, take the
   residual-stream activations after layer L at the last prompt token, and compute the
   principal components of their differences (PCA, as in the paper). Each component is
   printed with the manufacturers whose prompts project highest and lowest, so a person can
   label which components track manufacturer identity. Selected component indices are saved.
2. `train`: SFT again with a forward hook that removes the selected directions from layer
   L's output on every forward pass (activations x -> x - P x, P the projection onto the
   span of the chosen directions); gradients flow through the projected graph.
3. Evaluation is the coding eval split two ways: in-distribution (manufacturers seen in
   training, held-out reports) and out-of-distribution (manufacturers absent from training,
   and the 2025 test period). Both scores are reported side by side; a null result is
   reported as one.

Usage: python train/caft.py directions --layer 14; python train/caft.py train --layer 14
--components 0 3. Run `fe-eval caft-check` first: it measures whether manufacturer
identity predicts codes in the training period at all.
"""

from __future__ import annotations

import argparse
import json

from common import BASE_MODEL, BASE_REVISION, DATA, OUT, SEED, write_run_card


def last_token_acts(model, tok, prompts, layer):
    import torch

    acts = []
    for p in prompts:
        ids = tok.apply_chat_template(p, add_generation_prompt=True, return_tensors="pt").to(
            model.device
        )
        with torch.no_grad():
            out = model(ids, output_hidden_states=True)
        acts.append(out.hidden_states[layer + 1][0, -1].float().cpu())
    return torch.stack(acts)


def directions(args) -> None:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    rows = [json.loads(x) for x in (DATA / "sft.jsonl").read_text().splitlines()][: args.n]
    prompts = [r["messages"][:-1] for r in rows]
    tok = AutoTokenizer.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, revision=BASE_REVISION, torch_dtype=torch.bfloat16, device_map="auto"
    )
    a0 = last_token_acts(base, tok, prompts, args.layer)
    tuned = PeftModel.from_pretrained(base, str(OUT / "sft"))
    a1 = last_token_acts(tuned, tok, prompts, args.layer)
    diff = a1 - a0
    diff = diff - diff.mean(0, keepdim=True)
    _, _, v = torch.linalg.svd(diff, full_matrices=False)
    comps = v[: args.k]
    proj = diff @ comps.T
    makers = [r.get("manufacturer", "?") for r in rows]
    report = []
    for i in range(args.k):
        order = proj[:, i].argsort()
        report.append(
            {
                "component": i,
                "lowest": [makers[j] for j in order[:5].tolist()],
                "highest": [makers[j] for j in order[-5:].tolist()],
            }
        )
    OUT.mkdir(parents=True, exist_ok=True)
    torch.save({"layer": args.layer, "components": comps}, OUT / "caft_directions.pt")
    (OUT / "caft_directions.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


def train(args) -> None:
    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM
    from trl import SFTConfig, SFTTrainer

    saved = torch.load(OUT / "caft_directions.pt")
    q, _ = torch.linalg.qr(saved["components"][args.components].T)  # orthonormal basis

    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, revision=BASE_REVISION, torch_dtype=torch.bfloat16
    )
    basis = q.to(model.dtype)

    def ablate(module, inputs, output):
        hidden = output[0] if isinstance(output, tuple) else output
        b = basis.to(hidden.device)
        hidden = hidden - (hidden @ b) @ b.T
        return (hidden, *output[1:]) if isinstance(output, tuple) else hidden

    model.model.layers[saved["layer"]].register_forward_hook(ablate)
    data = load_dataset("json", data_files=str(DATA / "sft.jsonl"), split="train")
    out = OUT / "caft"
    cfg = SFTConfig(
        output_dir=str(out),
        seed=SEED,
        max_length=1024,
        num_train_epochs=1,
        per_device_train_batch_size=4,
        gradient_accumulation_steps=4,
        learning_rate=2e-4,
        save_strategy="no",
        report_to=[],
        bf16=True,
    )
    lora = LoraConfig(r=16, lora_alpha=32, task_type="CAUSAL_LM", target_modules="all-linear")
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=data, peft_config=lora)
    trainer.train()
    trainer.save_model(str(out))
    write_run_card(
        out,
        {
            "model": BASE_MODEL,
            "revision": BASE_REVISION,
            "kind": "caft",
            "layer": saved["layer"],
            "components": args.components,
        },
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("directions")
    d.add_argument("--layer", type=int, default=14)
    d.add_argument("--k", type=int, default=8)
    d.add_argument("--n", type=int, default=512)
    t = sub.add_parser("train")
    t.add_argument("--layer", type=int, default=14)
    t.add_argument("--components", type=int, nargs="+", required=True)
    args = ap.parse_args()
    directions(args) if args.cmd == "directions" else train(args)


if __name__ == "__main__":
    main()
