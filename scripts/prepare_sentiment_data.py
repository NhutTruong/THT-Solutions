"""
Prepare strict 3-class sentiment CSVs from mixed-source datasets.
Outputs: data/train.csv, data/dev.csv, data/test.csv

Expected inputs (default):
  - C:/Users/PC/Downloads/train1.csv  (label,text; label 0/1)
  - C:/Users/PC/Downloads/dev1.csv    (label,text; label 0/1)
  - C:/Users/PC/Downloads/test1.csv   (label,text; label 0/1)
  - C:/Users/PC/Downloads/train2.csv  (comment,label; label 1-5)
  - C:/Users/PC/Downloads/test2.csv   (comment,label; label 1-5)
"""
from __future__ import annotations

import csv
from pathlib import Path


DEFAULT_INPUTS = {
    "train": [
        r"C:\Users\PC\Downloads\train1.csv",
        r"C:\Users\PC\Downloads\train2.csv",
    ],
    "dev": [
        r"C:\Users\PC\Downloads\dev1.csv",
    ],
    "test": [
        r"C:\Users\PC\Downloads\test1.csv",
        r"C:\Users\PC\Downloads\test2.csv",
    ],
}


def _normalize_header(name: str) -> str:
    return name.replace("\ufeff", "").strip().lower()


def _map_label(raw: str) -> str | None:
    raw = str(raw).strip()
    if raw in {"0", "1"}:
        return "negative" if raw == "0" else "positive"
    if raw in {"1", "2", "3", "4", "5"}:
        # 1-2 negative, 3 neutral, 4-5 positive
        if raw in {"1", "2"}:
            return "negative"
        if raw == "3":
            return "neutral"
        return "positive"
    if raw.lower() in {"negative", "neutral", "positive"}:
        return raw.lower()
    return None


def _extract_row(row: dict) -> tuple[str, str] | None:
    key_map = { _normalize_header(k): k for k in row.keys() }
    text_key = key_map.get("text") or key_map.get("comment")
    label_key = key_map.get("label")
    if not text_key or not label_key:
        return None
    text = (row.get(text_key) or "").strip()
    if not text:
        return None
    label = _map_label(row.get(label_key))
    if not label:
        return None
    return text, label


def _load_rows(path: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            item = _extract_row(row)
            if item:
                rows.append(item)
    return rows


def _write_csv(out_path: Path, rows: list[tuple[str, str]]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["text", "label"])
        writer.writerows(rows)


def main() -> None:
    out_dir = Path("data")
    for split, files in DEFAULT_INPUTS.items():
        all_rows: list[tuple[str, str]] = []
        for f in files:
            all_rows.extend(_load_rows(f))
        out_path = out_dir / f"{split}.csv"
        _write_csv(out_path, all_rows)
        print(f"{split}: {len(all_rows)} rows -> {out_path}")


if __name__ == "__main__":
    main()
