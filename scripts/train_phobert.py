"""
Train PhoBERT sentiment model (optional).
Requires: transformers, torch, datasets, pandas.
Dataset CSV format: text,label (label: positive/neutral/negative)
"""
import argparse
from pathlib import Path

try:
    import pandas as pd
    from datasets import Dataset
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, Trainer, TrainingArguments
except Exception as exc:  # pragma: no cover
    raise SystemExit(
        "Missing dependencies for training. Install: transformers torch datasets pandas\n"
        f"Reason: {exc}"
    )


LABEL_MAP = {"negative": 0, "neutral": 1, "positive": 2}
ID2LABEL = {v: k for k, v in LABEL_MAP.items()}


def load_dataset(csv_path: Path):
    df = pd.read_csv(csv_path)
    if "text" not in df.columns or "label" not in df.columns:
        raise ValueError("CSV must contain 'text' and 'label' columns")
    df = df.dropna(subset=["text", "label"])
    df["label"] = df["label"].map(LABEL_MAP)
    if df["label"].isna().any():
        raise ValueError("Label must be one of: positive, neutral, negative")
    return Dataset.from_pandas(df)


def tokenize_fn(tokenizer, batch):
    return tokenizer(batch["text"], truncation=True, padding="max_length", max_length=128)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True, help="Path to CSV dataset")
    parser.add_argument("--model", default="vinai/phobert-base", help="Base PhoBERT model")
    parser.add_argument("--out", default="artifacts/sentiment/phobert-sentiment", help="Output dir")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch", type=int, default=8)
    args = parser.parse_args()

    dataset = load_dataset(Path(args.csv))
    dataset = dataset.train_test_split(test_size=0.2, seed=42)

    tokenizer = AutoTokenizer.from_pretrained(args.model, use_fast=False)
    tokenized = dataset.map(lambda x: tokenize_fn(tokenizer, x), batched=True)

    model = AutoModelForSequenceClassification.from_pretrained(
        args.model,
        num_labels=3,
        label2id=LABEL_MAP,
        id2label=ID2LABEL,
    )

    training_args = TrainingArguments(
        output_dir=args.out,
        evaluation_strategy="epoch",
        save_strategy="epoch",
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=args.batch,
        logging_dir=f"{args.out}/logs",
        load_best_model_at_end=True,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=tokenized["train"],
        eval_dataset=tokenized["test"],
        tokenizer=tokenizer,
    )
    trainer.train()
    trainer.save_model(args.out)
    tokenizer.save_pretrained(args.out)
    print(f"Saved model to {args.out}")


if __name__ == "__main__":
    main()
