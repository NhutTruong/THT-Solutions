from pathlib import Path

path = Path('backend/services/comment_service.py')
text = path.read_text(encoding='utf-8')
text = text.replace('"Ã¡ÂºÂ¨n danh"', '"áº¨n danh"')
text = text.replace("'Ã¡ÂºÂ¨n danh'", "'áº¨n danh'")
path.write_text(text, encoding='utf-8')
print('fixed encoding')
