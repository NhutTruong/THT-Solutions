from pathlib import Path

path = Path('backend/database.py')
text = path.read_text(encoding='utf-8')

if 'username' not in text:
    text = text.replace(
        '        comment_text TEXT NOT NULL,\n',
        '        comment_text TEXT NOT NULL,\n        username VARCHAR(255),\n'
    )

if 'if not _sqlite_has_column("comments", "username")' not in text:
    text = text.replace(
        '        if not _sqlite_has_table("comments"):\n            _sqlite_create_comments()\n',
        '        if not _sqlite_has_table("comments"):\n            _sqlite_create_comments()\n        if not _sqlite_has_column("comments", "username"):\n            _sqlite_add_column("comments", "username", "VARCHAR(255)")\n'
    )

path.write_text(text, encoding='utf-8')
print('updated database')
