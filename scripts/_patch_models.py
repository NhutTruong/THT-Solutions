from pathlib import Path

path = Path('backend/models.py')
text = path.read_text(encoding='utf-8')

if 'username = Column' not in text:
    target = '    comment_text = Column(UnicodeText if _use_unicode else Text, nullable=False)\n'
    insert = target + '    username = Column(Unicode(255) if _use_unicode else String(255), nullable=True)\n'
    if target in text:
        text = text.replace(target, insert)

path.write_text(text, encoding='utf-8')
print('updated models')
