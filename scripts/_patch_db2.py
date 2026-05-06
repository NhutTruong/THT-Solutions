from pathlib import Path

path = Path('backend/database.py')
text = path.read_text(encoding='utf-8')

text = text.replace('    Base.metadata.create_all(bind=engine)\n    _migrate_sqlite()\ndef _sqlite_has_column',
                    '    Base.metadata.create_all(bind=engine)\n    _migrate_sqlite()\n\n\ndef _sqlite_has_column')

if 'if not _sqlite_has_table("comments")' not in text:
    text = text.replace(
        '        if not _sqlite_has_column("news_articles", "content_hash"):\n            _sqlite_add_column("news_articles", "content_hash", "VARCHAR(64)")\n',
        '        if not _sqlite_has_column("news_articles", "content_hash"):\n            _sqlite_add_column("news_articles", "content_hash", "VARCHAR(64)")\n        if not _sqlite_has_table("comments"):\n            _sqlite_create_comments()\n'
    )

path.write_text(text, encoding='utf-8')
print('updated')
