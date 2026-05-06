from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
import os

input_path = r'D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_v2.docx'
output_path = r'D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_v4.docx'

os.makedirs(os.path.dirname(output_path), exist_ok=True)

def repair(text: str) -> str:
    if not text:
        return text
    if any(ch in text for ch in ['Ãƒ', 'Ã‚', 'Ã„', 'Ã†', 'Ã', 'Ãž', 'Ã”', 'Ã•', 'Ã–', 'Ã˜', 'Ã›', 'Ãœ', 'Ã', 'Ã¡', 'Ã ', 'Ã¢', 'Ã£', 'Ã¤', 'Ã¥', 'Ã¦', 'Ã§', 'Ã¨', 'Ã©', 'Ãª', 'Ã«', 'Ã¬', 'Ã­', 'Ã®', 'Ã¯', 'Ã±', 'Ã²', 'Ã³', 'Ã´', 'Ãµ', 'Ã¶', 'Ã¹', 'Ãº', 'Ã»', 'Ã¼', 'Ã½', 'Ã¿']):
        try:
            fixed = text.encode('cp1252', errors='ignore').decode('utf-8', errors='ignore')
            return fixed or text
        except Exception:
            return text
    return text

# Load existing docx
src = Document(input_path)

# Normalize font after repair
for paragraph in src.paragraphs:
    new_text = repair(paragraph.text)
    if new_text != paragraph.text:
        paragraph.text = new_text
    for run in paragraph.runs:
        run.font.name = 'Times New Roman'
        run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
        run.font.size = Pt(12)

for table in src.tables:
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                new_text = repair(paragraph.text)
                if new_text != paragraph.text:
                    paragraph.text = new_text
                for run in paragraph.runs:
                    run.font.name = 'Times New Roman'
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
                    run.font.size = Pt(12)

src.save(output_path)
print(output_path)
