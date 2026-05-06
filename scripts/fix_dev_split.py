"""
Ensure dev split contains all 3 labels by moving samples from train -> dev.
Usage: python scripts/fix_dev_split.py --min-per-label 50
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

REQUIRED = ["negative", "neutral", "positive"]


def _read_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return [row for row in reader]


def _write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["text", "label"])
        writer.writeheader()
        for row in rows:
            writer.writerow({"text": row["text"], "label": row["label"]})


def _count_by_label(rows: list[dict]) -> dict[str, int]:
    counts = {k: 0 for k in REQUIRED}
    for r in rows:
        label = (r.get("label") or "").strip().lower()
        if label in counts:
            counts[label] += 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-per-label", type=int, default=50)
    args = parser.parse_args()

    base = Path("data")
    train_path = base / "train.csv"
    dev_path = base / "dev.csv"
    if not train_path.exists() or not dev_path.exists():
        raise SystemExit("Missing data/train.csv or data/dev.csv")

    train_rows = _read_rows(train_path)
    dev_rows = _read_rows(dev_path)

    dev_counts = _count_by_label(dev_rows)
    missing = [k for k, v in dev_counts.items() if v < args.min_per_label]
    if not missing:
        print("dev already has enough samples for all labels.")
        return

    # Move samples from train to dev for missing labels
    new_dev = list(dev_rows)
    new_train = []
    moved = {k: 0 for k in REQUIRED}

    for row in train_rows:
        label = (row.get("label") or "").strip().lower()
        if label in missing and dev_counts[label] + moved[label] < args.min_per_label:
            new_dev.append(row)
            moved[label] += 1
        else:
            new_train.append(row)

    _write_rows(dev_path, new_dev)
    _write_rows(train_path, new_train)

    print("Moved samples to dev:")
    for label in REQUIRED:
        print(f"- {label}: {moved[label]}")
    print(f"train: {len(new_train)} rows | dev: {len(new_dev)} rows")


if __name__ == "__main__":
    main()
