"""
Chạy tay nhiều backbone sentiment qua backend utils (không phải pytest).
Usage:
  python scripts/devcheck_sentiment_models.py --models phobert,xlmr --text "Sản phẩm rất tốt"
"""
import argparse
import os
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _local_weights(leaf: str) -> Path:
    a = ROOT / "artifacts" / "sentiment" / leaf
    return a if a.exists() else (ROOT / "models" / leaf)


# Ưu tiên artifacts/sentiment, sau đó models/ (legacy)
local_pho = _local_weights("phoBERT")
local_xlmr = _local_weights("XLM-R")
if local_pho.exists():
    os.environ.setdefault("SENTIMENT_MODEL", str(local_pho))
    os.environ.setdefault("PHOBERT_MODEL", str(local_pho))
if local_xlmr.exists():
    os.environ.setdefault("XLMR_MODEL", str(local_xlmr))

from backend.utils.ai_service import analyze_sentiment


DEFAULT_TEXTS = [
    "Shop giao hàng nhanh, đóng gói kỹ, rất hài lòng",
    "Bình thường, tạm được",
    "Sản phẩm lỗi, hỗ trợ kém, thất vọng",
]


def parse_models(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--models",
        default="phobert,xlmr",
        help="Comma-separated model keys (phobert,xlmr)",
    )
    parser.add_argument(
        "--text",
        action="append",
        help="Text to analyze (repeatable). If omitted, use default examples.",
    )
    args = parser.parse_args()

    texts = args.text if args.text else DEFAULT_TEXTS
    models = parse_models(args.models)

    for model_key in models:
        print(f"\n=== Model: {model_key} ===")
        for t in texts:
            result = analyze_sentiment(t, model_key=model_key)
            label = result.get("label", "neutral")
            score = result.get("score", 0.0)
            print(f"- {label} ({score:.3f}) | {t}")


if __name__ == "__main__":
    main()
