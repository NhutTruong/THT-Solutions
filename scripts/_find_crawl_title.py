from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
idx = text.find('crawl</h3>')
print(idx)
print(text[idx-40:idx+40])
