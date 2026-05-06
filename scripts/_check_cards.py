from pathlib import Path
text = Path('frontend/src/pages/Crawl.jsx').read_text(encoding='utf-8')
idxs = []
pos = 0
while True:
    idx = text.find('<div className="card">', pos)
    if idx == -1:
        break
    idxs.append(idx)
    pos = idx + 1
print(idxs)
print(text[text.find('      {commentSummary && ('):text.find('      {commentSummary && (')+200])
