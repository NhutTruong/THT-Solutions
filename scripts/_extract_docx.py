import zipfile, re
from pathlib import Path
candidates = list(Path(r"c:\Users\PC\Downloads").glob("*.docx"))
match = [p for p in candidates if "SCI-ITF" in p.name]
if not match:
    raise SystemExit("No match")
p = match[0]
with zipfile.ZipFile(p) as z:
    xml = z.read('word/document.xml').decode('utf-8', errors='ignore')
texts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml)
text = "\n".join(t.replace('&amp;','&').replace('&lt;','<').replace('&gt;','>') for t in texts)
Path(r"D:\Reputa-Demo\docs\_docx_extract.txt").write_text(text, encoding='utf-8')
print('WROTE')
