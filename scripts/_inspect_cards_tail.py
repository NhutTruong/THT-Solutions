from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
for idx in [13343, 17835]:
    print('---', idx, '---')
    print(text[idx:idx+120])
