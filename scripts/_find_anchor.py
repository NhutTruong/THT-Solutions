from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
print(text.find('Káº¿t quáº£ crawl'))
