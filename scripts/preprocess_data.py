import argparse
import csv
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine, text

from backend.config import settings
from backend.utils.text_processing import clean_article_text, normalize_unicode, strip_html


def _clean_comment(text: str) -> str:
    cleaned = normalize_unicode(strip_html(text or ""))
    return cleaned


def _strip_markdown_artifacts(text: str) -> str:
    cleaned = re.sub(r"\[\]\([^\)]*\)", " ", text)
    cleaned = re.sub(r"javascript:[^\s\)]+", " ", cleaned)
    cleaned = re.sub(r"\bĐỌC\s+NGAY\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _strip_noise_phrases(text: str) -> str:
    cleaned = re.sub(r"\bvà\s+\d+\s+tác giả khác\b", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"Ẩn danh đăng bài viết.*?(ĐỌC NGAY|$)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bĐỌC\s+NGAY\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _dedupe_leading_title(text: str, title: str | None) -> str:
    if not title:
        return text
    t = title.strip()
    if not t:
        return text
    prefix = f"{t} {t}"
    if text.startswith(prefix):
        return text[len(t) + 1 :]
    return text


def _fix_camel_spacing(text: str) -> str:
    # Insert space between lowercase and uppercase letters safely for Unicode.
    if not text:
        return text
    buf = [text[0]]
    for prev, curr in zip(text, text[1:]):
        if prev.isalpha() and curr.isalpha() and prev.islower() and curr.isupper():
            buf.append(" ")
        buf.append(curr)
    return "".join(buf)


def _slice_from_title(text: str, title: str | None) -> str:
    if not title:
        return text
    hay = text.lower()
    needle = title.lower().strip()
    if not needle:
        return text
    idx = hay.find(needle)
    if idx > 0:
        return text[idx:]
    return text


def _slice_from_date(text: str) -> str:
    match = re.search(r"\b\d{1,2}/\d{1,2}/\d{4}\b", text)
    if match and match.start() > 0:
        return text[match.start():]
    match = re.search(r"\bGMT\+7\b", text)
    if match and match.start() > 0:
        return text[match.start():]
    return text


def _strip_author_block(text: str, max_scan: int = 40) -> str:
    tokens = text.split()
    if not tokens:
        return text
    limit = min(len(tokens), max_scan)
    cleaned = []
    i = 0
    while i < limit:
        token = tokens[i]
        if token.isupper() and len(token) >= 3:
            j = i
            while j < limit and tokens[j].isupper() and len(tokens[j]) >= 3:
                j += 1
            if j - i >= 2:
                i = j
                continue
        cleaned.append(token)
        i += 1
    cleaned.extend(tokens[limit:])
    return " ".join(cleaned)


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Preprocess articles/comments for training or QA.")
    parser.add_argument("--out-dir", default="data/processed", help="Output directory")
    parser.add_argument("--min-length", type=int, default=20, help="Minimum text length to keep")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of rows per table (0 = all)")
    parser.add_argument("--include-articles", action="store_true", help="Export cleaned articles")
    parser.add_argument("--include-comments", action="store_true", help="Export cleaned comments")
    args = parser.parse_args()

    if not args.include_articles and not args.include_comments:
        args.include_articles = True
        args.include_comments = True

    engine = create_engine(settings.DATABASE_URL)
    out_dir = Path(args.out_dir)

    if args.include_articles:
        sql = """
            SELECT id, title, content, sentiment, sentiment_score, source_url
            FROM news_articles
            ORDER BY id DESC
        """
        if args.limit:
            sql += f" LIMIT {int(args.limit)}"
        rows = []
        total = 0
        with engine.connect() as conn:
            for row in conn.execute(text(sql)):
                total += 1
                content = row.content or row.title or ""
                raw_text = strip_html(str(content))
                raw_text = _strip_markdown_artifacts(raw_text)
                cleaned = clean_article_text(raw_text)
                cleaned = _slice_from_title(cleaned, row.title)
                cleaned = _slice_from_date(cleaned)
                cleaned = _strip_author_block(cleaned)
                cleaned = _strip_noise_phrases(cleaned)
                cleaned = _dedupe_leading_title(cleaned, row.title)
                cleaned = _fix_camel_spacing(cleaned)
                if any(
                    phrase in cleaned.lower()
                    for phrase in ("đang tải dữ liệu", "không tìm thấy đường dẫn")
                ):
                    continue
                if len(cleaned) < args.min_length:
                    continue
                rows.append(
                    {
                        "id": row.id,
                        "text": cleaned,
                        "sentiment": row.sentiment,
                        "sentiment_score": row.sentiment_score,
                        "source_url": row.source_url,
                    }
                )
        _write_csv(
            out_dir / "articles_clean.csv",
            rows,
            ["id", "text", "sentiment", "sentiment_score", "source_url"],
        )
        print(f"Articles: {len(rows)}/{total} kept (min_length={args.min_length})")

    if args.include_comments:
        sql = """
            SELECT id, comment_text, sentiment, sentiment_score, article_url
            FROM comments
            ORDER BY id DESC
        """
        if args.limit:
            sql += f" LIMIT {int(args.limit)}"
        rows = []
        total = 0
        with engine.connect() as conn:
            for row in conn.execute(text(sql)):
                total += 1
                cleaned = _clean_comment(str(row.comment_text or ""))
                if len(cleaned) < args.min_length:
                    continue
                rows.append(
                    {
                        "id": row.id,
                        "text": cleaned,
                        "sentiment": row.sentiment,
                        "sentiment_score": row.sentiment_score,
                        "article_url": row.article_url,
                    }
                )
        _write_csv(
            out_dir / "comments_clean.csv",
            rows,
            ["id", "text", "sentiment", "sentiment_score", "article_url"],
        )
        print(f"Comments: {len(rows)}/{total} kept (min_length={args.min_length})")

    print(f"Done. Output: {out_dir.resolve()}")


if __name__ == "__main__":
    main()
