"""
Inspect model label mapping and quick predictions.
Usage:
  python scripts/inspect_model_labels.py --model phobert
  python scripts/inspect_model_labels.py --model xlmr
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
LOCAL_MODELS = {
    "phobert": ROOT / "models" / "phoBERT",
    "xlmr": ROOT / "models" / "XLM-R",
}

SAMPLE_TEXTS = [
    "Rất hài lòng, dịch vụ tuyệt vời.",
    "Sản phẩm bình thường, dùng tạm ổn.",
    "Quá tệ, rất thất vọng.",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["phobert", "xlmr"], default="phobert")
    args = parser.parse_args()

    model_path = LOCAL_MODELS[args.model]
    if not model_path.exists():
        raise SystemExit(f"Model not found: {model_path}")

    tokenizer = AutoTokenizer.from_pretrained(str(model_path), use_fast=False, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(str(model_path), local_files_only=True)
    model.eval()

    print("Model:", args.model)
    print("num_labels:", getattr(model.config, "num_labels", None))
    print("id2label:", getattr(model.config, "id2label", None))
    print("label2id:", getattr(model.config, "label2id", None))

    with torch.no_grad():
        inputs = tokenizer(SAMPLE_TEXTS, return_tensors="pt", padding=True, truncation=True, max_length=256)
        probs = torch.softmax(model(**inputs).logits, dim=-1).cpu().tolist()
        for text, p in zip(SAMPLE_TEXTS, probs):
            top = max(range(len(p)), key=lambda i: p[i])
            print(f"- {text}")
            print("  probs:", [round(x, 4) for x in p], "top:", top)


if __name__ == "__main__":
    main()
