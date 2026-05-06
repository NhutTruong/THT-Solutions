#!/usr/bin/env python3
"""Ghép docs/thesis/part1.md … part4.md → docs/thesis_report_content.md (chuẩn hoá, bỏ trùng)."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PARTS = [REPO / "docs" / "thesis" / f"part{i}.md" for i in range(1, 5)]
OUT = REPO / "docs" / "thesis_report_content.md"

HEADER = """<!--
  Báo cáo đồ án Reputa-Demo — nguồn ghép: docs/thesis/part1.md … part4.md.
  Tạo lại: python tools/merge_thesis_parts.py
  Định dạng Word: Times New Roman 13 hoặc 14 pt; giãn dòng Multiple 1,25 (python tools/export_thesis_docx.py).
-->

"""


def strip_html_comment(text: str) -> str:
    t = text.lstrip()
    if t.startswith("<!--"):
        end = text.find("-->")
        if end != -1:
            return text[end + 3 :].lstrip("\n")
    return text


def main() -> None:
    bodies = []
    for p in PARTS:
        if not p.is_file():
            raise SystemExit(f"Thiếu {p}")
        bodies.append(strip_html_comment(p.read_text(encoding="utf-8")))

    p2 = bodies[1]
    cut = "### Ghi chú định dạng (áp dụng khi ghép"
    if cut in p2:
        p2 = p2.split(cut)[0].rstrip()
    bodies[1] = p2

    p3 = bodies[2]
    cut3 = "### 5.7 Ghi chú định dạng khi ghép"
    if cut3 in p3:
        p3 = p3.split(cut3)[0].rstrip()
    p3 = re.sub(r"\n---\s*\n\s*\*\(Hết PART 3[^*]*\*\)\s*$", "", p3, flags=re.DOTALL).rstrip()
    bodies[2] = p3

    p4 = bodies[3]
    cut4 = "### Ghi chú định dạng Word"
    if cut4 in p4:
        p4 = p4.split(cut4)[0].rstrip()
    p4 = re.sub(r"\n---\s*\n\s*\*\(Hết PART 4[^*]*\*\)\s*$", "", p4, flags=re.DOTALL).rstrip()
    bodies[3] = p4

    out = HEADER + "\n\n---\n\n".join(b.rstrip() for b in bodies) + "\n"
    while "\n---\n\n---\n" in out:
        out = out.replace("\n---\n\n---\n", "\n---\n")
    OUT.write_text(out, encoding="utf-8")
    print(f"Đã ghi {OUT} ({len(out.splitlines())} dòng)")


if __name__ == "__main__":
    main()
