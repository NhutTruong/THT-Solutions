import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.database import SessionLocal
from backend.services.analysis_report_service import build_analysis_report


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze data + topic classification report.")
    parser.add_argument("--out-dir", default="data/processed", help="Output directory")
    parser.add_argument("--limit-articles", type=int, default=0, help="Limit number of articles (0 = all)")
    parser.add_argument("--limit-comments", type=int, default=0, help="Limit number of comments (0 = all)")
    parser.add_argument("--top-keywords", type=int, default=20, help="Top keywords to report")
    parser.add_argument("--top-negative", type=int, default=5, help="Top negative comments to report")
    parser.add_argument("--skip-classification", action="store_true", help="Skip topic classification export")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    db = SessionLocal()

    try:
        report, classification_rows = build_analysis_report(
            db=db,
            limit_articles=args.limit_articles,
            limit_comments=args.limit_comments,
            top_keywords=args.top_keywords,
            top_negative=args.top_negative,
            include_classification=not args.skip_classification,
        )

        _write_json(out_dir / "analysis_report.json", report)

        _write_csv(
            out_dir / "topic_stats.csv",
            report.get("topic_stats", []),
            [
                "topic_id",
                "topic_name",
                "category",
                "article_count",
                "comment_count",
                "positive_count",
                "neutral_count",
                "negative_count",
                "negative_ratio",
            ],
        )

        if classification_rows:
            _write_csv(
                out_dir / "topic_classification.csv",
                classification_rows,
                [
                    "article_id",
                    "source_url",
                    "title",
                    "assigned_topic_id",
                    "assigned_topic_name",
                    "matched_topic_ids",
                    "matched_topic_names",
                    "matched_keywords",
                    "match_count",
                ],
            )

        print(f"Done. Output: {out_dir.resolve()}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
