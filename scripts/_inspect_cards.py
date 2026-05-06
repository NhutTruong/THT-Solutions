from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
start = 0
idxs = []
while True:
    idx = text.find('<div className="card">', start)
    if idx == -1:
        break
    idxs.append(idx)
    start = idx + 1
print(idxs)
for idx in idxs[-2:]:
    print('---', idx, '---')
    print(text[idx:idx+200])
