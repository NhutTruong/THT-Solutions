from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt

input_path = r"D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_final.docx"
output_path = r"D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_final_v2.docx"

def set_cell_text(cell, text):
    cell.text = text
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.name = "Times New Roman"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
            run.font.size = Pt(12)

# Timeline rows: (No, Tiáº¿n trÃ¬nh, Thá»i gian, Báº¯t Ä‘áº§u, Káº¿t thÃºc)
rows = [
    ("1", "Kháº£o sÃ¡t & thu tháº­p yÃªu cáº§u", "5 ngÃ y", "12/03/2025", "16/03/2025"),
    ("2", "Thiáº¿t káº¿ há»‡ thá»‘ng & CSDL", "7 ngÃ y", "17/03/2025", "23/03/2025"),
    ("3", "XÃ¢y dá»±ng backend & crawl", "18 ngÃ y", "24/03/2025", "10/04/2025"),
    ("4", "XÃ¢y dá»±ng frontend & dashboard", "15 ngÃ y", "11/04/2025", "25/04/2025"),
    ("5", "TÃ­ch há»£p NLP & cáº£nh bÃ¡o", "10 ngÃ y", "26/04/2025", "05/05/2025"),
    ("6", "Kiá»ƒm thá»­, Ä‘Ã¡nh giÃ¡, bÃ¡o cÃ¡o", "10 ngÃ y", "06/05/2025", "15/05/2025"),
]

doc = Document(input_path)

# The timeline is the second table in this doc
if len(doc.tables) < 2:
    raise SystemExit("Timeline table not found.")

table = doc.tables[1]

# Ensure table has enough rows (header + 6 rows)
if len(table.rows) < 7:
    raise SystemExit("Timeline table has insufficient rows.")

for i, row_data in enumerate(rows, start=1):
    for col, value in enumerate(row_data):
        set_cell_text(table.cell(i, col), value)

doc.save(output_path)
print(output_path)
