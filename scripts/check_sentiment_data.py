"""
Check 3-class sentiment CSVs for required labels.
Expected format: text,label with label in {negative, neutral, positive}
"""
from __future__ import annotations

import csv
from pathlib import Path

REQUIRED = {"negative", "neutral", "positive"}


def _read_counts(path: Path) -> dict[str, int]:
    counts = {k: 0 for k in REQUIRED}
    total = 0
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total += 1
            label = (row.get("label") or "").strip().lower()
            if label in counts:
                counts[label] += 1
    counts["_total"] = total
    return counts


def _print_counts(name: str, counts: dict[str, int]) -> None:
    print(f"{name}: total={counts['_total']} | "
          f"neg={counts['negative']} neu={counts['neutral']} pos={counts['positive']}")


def main() -> None:
    base = Path("data")
    missing_files = [p for p in [base / "train.csv", base / "dev.csv", base / "test.csv"] if not p.exists()]
    if missing_files:
        raise SystemExit(f"Missing files: {', '.join(str(p) for p in missing_files)}")

    for split in ["train", "dev", "test"]:
        path = base / f"{split}.csv"
        counts = _read_counts(path)
        _print_counts(split, counts)
        missing = [k for k in REQUIRED if counts[k] == 0]
        if missing:
            raise SystemExit(f"{split} is missing labels: {', '.join(missing)}")

    print("OK: All splits contain negative, neutral, positive.")


if __name__ == "__main__":
    main()
