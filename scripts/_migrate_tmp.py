from pathlib import Path

path = Path('backend/database.py')
text = path.read_text(encoding='utf-8')
lines = text.splitlines()

for idx, line in enumerate(lines):
    if '_sqlite_add_column("news_articles", "content_hash"' in line:
        if not any('_sqlite_has_table("comments")' in l for l in lines[idx:idx+6]):
            lines.insert(idx + 1, '        if not _sqlite_has_table("comments"):')
            lines.insert(idx + 2, '            _sqlite_create_comments()')
        break

text = "\n".join(lines)

if 'def _sqlite_has_table' not in text:
    text += """\n\n
def _sqlite_has_table(table: str) -> bool:\n    if not settings.DATABASE_URL.startswith(\"sqlite\"):\n        return True\n    with engine.connect() as conn:\n        rows = conn.execute(\n            text(\"SELECT name FROM sqlite_master WHERE type='table' AND name=:table\"),\n            {\"table\": table}\n        ).fetchall()\n    return len(rows) > 0\n\n\ndef _sqlite_create_comments() -> None:\n    if not settings.DATABASE_URL.startswith(\"sqlite\"):\n        return\n    ddl = \"\"\"\n    CREATE TABLE IF NOT EXISTS comments (\n        id INTEGER PRIMARY KEY,\n        news_article_id INTEGER NOT NULL,\n        source VARCHAR(50) NOT NULL,\n        article_url VARCHAR(500) NOT NULL,\n        comment_text TEXT NOT NULL,\n        like_count INTEGER DEFAULT 0,\n        reply_count INTEGER DEFAULT 0,\n        created_at DATETIME,\n        sentiment VARCHAR(20) NOT NULL,\n        sentiment_score FLOAT,\n        comment_hash VARCHAR(64) NOT NULL,\n        FOREIGN KEY(news_article_id) REFERENCES news_articles (id)\n    );\n    \"\"\"\n    with engine.connect() as conn:\n        conn.execute(text(ddl))\n"""

path.write_text(text + "\n", encoding='utf-8')
print('updated')
