from pathlib import Path

text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
start = text.find('<div className="flex flex-wrap items-center justify-between gap-4 mb-4">')
print(start)
print(text[start:start+300])
