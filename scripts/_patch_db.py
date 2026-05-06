from pathlib import Path
import re

path = Path('backend/database.py')
text = path.read_text(encoding='utf-8')

insert = """

def _sqlite_has_table(table: str) -> bool:
    if not settings.DATABASE_URL.startswith(\"sqlite\"):
        return True
    with engine.connect() as conn:
        rows = conn.execute(
            text(\"SELECT name FROM sqlite_master WHERE type='table' AND name=:table\"),
            {\"table\": table}
        ).fetchall()
    return len(rows) > 0


def _sqlite_create_comments() -> None:
    if not settings.DATABASE_URL.startswith(\"sqlite\"):
        return
    ddl = \"\"\"
    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY,
        news_article_id INTEGER NOT NULL,
        source VARCHAR(50) NOT NULL,
        article_url VARCHAR(500) NOT NULL,
        comment_text TEXT NOT NULL,
        like_count INTEGER DEFAULT 0,
        reply_count INTEGER DEFAULT 0,
        created_at DATETIME,
        sentiment VARCHAR(20) NOT NULL,
        sentiment_score FLOAT,
        comment_hash VARCHAR(64) NOT NULL,
        FOREIGN KEY(news_article_id) REFERENCES news_articles (id)
    );
    \"\"\"
    with engine.connect() as conn:
        conn.execute(text(ddl))
"""

if 'def _sqlite_has_table' not in text:
    pattern = r"def _sqlite_add_column[\s\S]*?\)\n"
    m = re.search(pattern, text)
    if not m:
        raise SystemExit('pattern not found')
    insert_at = m.end()
    text = text[:insert_at] + insert + text[insert_at:]

if 'def _migrate_sqlite' in text and 'comments' not in text:
    text = text.replace(
        '        if not _sqlite_has_column("news_articles", "content_hash"):\n            _sqlite_add_column("news_articles", "content_hash", "VARCHAR(64)")\n',
        '        if not _sqlite_has_column("news_articles", "content_hash"):\n            _sqlite_add_column("news_articles", "content_hash", "VARCHAR(64)")\n        if not _sqlite_has_table("comments"):\n            _sqlite_create_comments()\n'
    )

path.write_text(text, encoding='utf-8')
print('updated')
