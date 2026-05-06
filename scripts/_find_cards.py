from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
idxs = []
start = 0
while True:
    idx = text.find('<div className="card">', start)
    if idx == -1:
        break
    idxs.append(idx)
    start = idx + 1
print(idxs)
