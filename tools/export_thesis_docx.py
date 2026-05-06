#!/usr/bin/env python3
"""
Xuất báo cáo đồ án từ Markdown → Word (.docx), dùng python-docx.

Chạy từ thư mục gốc repo (Windows / Linux):
  pip install -r requirements-thesis.txt
  python tools/export_thesis_docx.py

Mặc định:
  Đọc:  docs/thesis_report_content.md
  Ghi:  docs/thesis_report.docx

Tùy chọn:
  python tools/export_thesis_docx.py --md path/to.md --out path/to.docx --font-pt 14 --line-multiple 1.25

Mục lục tự động trong Word: References → Table of Contents (Heading 1–3 đã gán).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MD = REPO_ROOT / "docs" / "thesis_report_content.md"
DEFAULT_OUT = REPO_ROOT / "docs" / "thesis_report.docx"

# Caption dạng: **Hình 4.1 — mô tả...** (dấu gạch — – -)
FIGURE_CAPTION_RE = re.compile(
    r"^\*\*Hình\s+(\d+)\.(\d+)\s*[—–\-]\s*(.+)\*\*\s*$",
    re.UNICODE,
)


def _set_run_font_eastasia(run, name: str, size_pt: float | None = None) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.name = name
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:eastAsia"), name)
    if size_pt is not None:
        run.font.size = Pt(size_pt)


def _add_mixed_run(paragraph, text: str, default_size_pt: float | None = None) -> None:
    """Hỗ trợ **in đậm** và `mã nội dòng` đơn giản (không lồng)."""
    from docx.shared import Pt

    pos = 0
    pattern = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
    for m in pattern.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run(text[pos : m.start()])
            if default_size_pt:
                r.font.size = Pt(default_size_pt)
        if m.group(1) is not None:
            r = paragraph.add_run(m.group(1))
            r.bold = True
        else:
            r = paragraph.add_run(m.group(2))
            r.font.name = "Consolas"
            _set_run_font_eastasia(r, "Consolas", 10)
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        if default_size_pt:
            r.font.size = Pt(default_size_pt)


def _configure_styles(doc, font_pt: float) -> None:
    from docx.shared import Pt

    for name in ("Normal", "List Bullet", "List Number"):
        if name not in doc.styles:
            continue
        st = doc.styles[name]
        st.font.name = "Times New Roman"
        st.font.size = Pt(font_pt)
    for lvl in range(1, 4):
        hn = f"Heading {lvl}"
        if hn not in doc.styles:
            continue
        st = doc.styles[hn]
        st.font.name = "Times New Roman"
        st.font.bold = True
        st.font.size = Pt(font_pt if lvl >= 2 else max(font_pt, 14))


def _polish_paragraphs(doc, font_pt: float, line_multiple: float) -> None:
    from docx.enum.text import WD_LINE_SPACING
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.shared import Pt
    from docx.table import Table

    def polish_one(p) -> None:
        pf = p.paragraph_format
        pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        pf.line_spacing = line_multiple
        style_name = (p.style.name if p.style else "") or ""
        base = font_pt
        if style_name.startswith("Heading 1"):
            base = max(font_pt, 14)
        for run in p.runs:
            fn = (run.font.name or "").strip()
            if fn == "Consolas":
                sz = run.font.size.pt if run.font.size else max(9.0, font_pt - 4)
                _set_run_font_eastasia(run, "Consolas", sz)
                continue
            if not run.font.size:
                run.font.size = Pt(base)
            if not fn or fn == "None":
                run.font.name = "Times New Roman"
            sz = run.font.size.pt if run.font.size else base
            _set_run_font_eastasia(run, "Times New Roman", sz)

    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            from docx.text.paragraph import Paragraph

            polish_one(Paragraph(child, doc))
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            for row in tbl.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        polish_one(p)


def markdown_to_document(md_text: str, font_pt: float, line_multiple: float):
    from docx import Document
    from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
    from docx.shared import Cm

    doc = Document()
    _configure_styles(doc, font_pt)

    sec = doc.sections[0]
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.5)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(2.0)

    lines = md_text.replace("\r\n", "\n").split("\n")
    i = 0
    in_code = False
    code_buf: list[str] = []
    in_html_comment = False

    def flush_code() -> None:
        if not code_buf:
            return
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.5)
        run = p.add_run("\n".join(code_buf))
        run.font.name = "Consolas"
        _set_run_font_eastasia(run, "Consolas", max(9.0, font_pt - 4))
        code_buf.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if in_html_comment:
            if "-->" in stripped:
                in_html_comment = False
            i += 1
            continue
        if stripped.startswith("<!--"):
            if "-->" not in stripped:
                in_html_comment = True
            i += 1
            continue

        if stripped.startswith("```"):
            if not in_code:
                in_code = True
            else:
                flush_code()
                in_code = False
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        if stripped == "---":
            i += 1
            continue

        if stripped.startswith("|") and stripped.count("|") >= 2:
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row_line = lines[i].strip()
                if re.match(r"^\|\s*[-:| \t]+\s*\|", row_line):
                    i += 1
                    continue
                cells = [c.strip() for c in row_line.strip("|").split("|")]
                rows.append(cells)
                i += 1
            if rows:
                ncols = max(len(r) for r in rows)
                table = doc.add_table(rows=len(rows), cols=ncols)
                table.style = "Table Grid"
                for ri, row in enumerate(rows):
                    for ci in range(ncols):
                        val = row[ci] if ci < len(row) else ""
                        cell = table.rows[ri].cells[ci]
                        cell.text = ""
                        p = cell.paragraphs[0]
                        _add_mixed_run(p, val, font_pt)
            continue

        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            title = stripped[level:].strip()
            if level == 1:
                p = doc.add_heading(title, level=0)
                p.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            elif level == 2:
                doc.add_heading(title, level=1)
            elif level == 3:
                doc.add_heading(title, level=2)
            else:
                doc.add_heading(title, level=3)
            i += 1
            continue

        m_fig = FIGURE_CAPTION_RE.match(stripped)
        if m_fig:
            cap = f"Hình {m_fig.group(1)}.{m_fig.group(2)} — {m_fig.group(3).strip()}"
            p = doc.add_paragraph()
            p.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            r = p.add_run(cap)
            r.bold = True
            from docx.shared import Pt

            r.font.size = Pt(font_pt)
            _set_run_font_eastasia(r, "Times New Roman", font_pt)
            ph = doc.add_paragraph()
            ph.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            pr = ph.add_run(
                "[Placeholder ảnh — chèn PNG theo docs/thesis/FIGURES_README.md; "
                "khuyến nghị chiều ngang ~14 cm, căn giữa, caption giữ ngay dưới ảnh]"
            )
            pr.italic = True
            from docx.shared import Pt

            pr.font.size = Pt(max(10.0, font_pt - 1))
            _set_run_font_eastasia(pr, "Times New Roman", max(10.0, font_pt - 1))
            i += 1
            continue

        if stripped.startswith("- ") or stripped.startswith("* "):
            doc.add_paragraph(stripped[2:].strip(), style="List Bullet")
            i += 1
            continue

        m_num = re.match(r"^\d+\.\s+(.*)$", stripped)
        if m_num:
            doc.add_paragraph(m_num.group(1).strip(), style="List Number")
            i += 1
            continue

        p = doc.add_paragraph()
        _add_mixed_run(p, stripped, font_pt)
        i += 1

    flush_code()
    _polish_paragraphs(doc, font_pt, line_multiple)
    return doc


def main() -> None:
    try:
        from docx import Document  # noqa: F401
    except ImportError as e:
        print("Cần cài: pip install -r requirements-thesis.txt", file=sys.stderr)
        print(f"Chi tiết: {e}", file=sys.stderr)
        raise SystemExit(1)

    ap = argparse.ArgumentParser(description="Markdown → DOCX (thesis)")
    ap.add_argument("--md", type=Path, default=DEFAULT_MD, help="File Markdown nguồn")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="File .docx đích")
    ap.add_argument("--font-pt", type=float, default=14.0, help="Cỡ chữ Times New Roman (13 hoặc 14)")
    ap.add_argument(
        "--line-multiple",
        type=float,
        default=1.25,
        help="Giãn dòng Multiple (1.25 hoặc 1.5 — mặc định 1.25 nhất quán)",
    )
    args = ap.parse_args()
    md_path: Path = args.md
    out_path: Path = args.out
    if not md_path.is_file():
        raise SystemExit(f"Không tìm thấy {md_path}")

    text = md_path.read_text(encoding="utf-8")
    doc = markdown_to_document(text, font_pt=args.font_pt, line_multiple=args.line_multiple)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    print(f"Đã ghi: {out_path}")


if __name__ == "__main__":
    main()
