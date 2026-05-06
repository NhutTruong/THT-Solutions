from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
import os

output_path = r'D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_v3.docx'
os.makedirs(os.path.dirname(output_path), exist_ok=True)

def fix(text):
    return text.encode('cp1252').decode('utf-8')

doc = Document()

style = doc.styles['Normal']
style.font.name = 'Times New Roman'
style._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
style.font.size = Pt(12)

def add_paragraph(text, bold=False, center=False):
    p = doc.add_paragraph()
    run = p.add_run(fix(text))
    run.bold = bold
    run.font.name = 'Times New Roman'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    run.font.size = Pt(12)
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p

header_lines = [
    'SCA-Khoa CÃ´ng Nghá»‡ ThÃ´ng Tin                                             SCA.ITF/BM-KLTN01',
    'TRÆ¯á»œNG KHOA Há»ŒC MÃY TÃNH & TRÃ TUá»† NHÃ‚N Táº O',
    'KHOA CÃ”NG NGHá»† THÃ”NG TIN',
    'NgÃ nh CÃ´ng Nghá»‡ Pháº§n Má»m',
    '',
]
for line in header_lines:
    add_paragraph(line, bold=False, center=False)

add_paragraph('Äá»€ CÆ¯Æ NG CHI TIáº¾T', bold=True, center=True)

add_paragraph('TÃªn Ä‘á» tÃ i: XÃ‚Y Dá»°NG Há»† THá»NG GIÃM SÃT VÃ€ Cáº¢NH BÃO DÆ¯ LUáº¬N TRÃŠN Máº NG XÃƒ Há»˜I')
add_paragraph('TÃªn Ä‘á» tÃ i Tiáº¿ng Anh: Social Media Public Opinion Monitoring and Alerting System')
add_paragraph('Giáº£ng viÃªn hÆ°á»›ng dáº«n: ........................................    ÄÆ¡n vá»‹: ........................................')
add_paragraph('Thá»i gian thá»±c hiá»‡n: .......... (thÃ¡ng)')
add_paragraph('NgÃ y báº¯t Ä‘áº§u: ....../....../......    NgÃ y káº¿t thÃºc: ....../....../......')
add_paragraph('Sinh viÃªn/NhÃ³m thá»±c hiá»‡n: ........................................')

student_table = doc.add_table(rows=6, cols=6)
student_table.style = 'Table Grid'
headers = ['TT', 'Há» vÃ  tÃªn sinh viÃªn', 'MÃ£ sá»‘ sinh viÃªn', 'Sá»‘ Ä‘iá»‡n thoáº¡i', 'Äá»‹a chá»‰ e-mail', 'Vai trÃ²']
for idx, text in enumerate(headers):
    cell = student_table.cell(0, idx)
    cell.text = fix(text)
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.name = 'Times New Roman'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
            run.font.size = Pt(12)

for i in range(1, 6):
    student_table.cell(i, 0).text = str(i)
    if i == 1:
        student_table.cell(i, 5).text = fix('NhÃ³m trÆ°á»Ÿng')
    for j in range(6):
        for paragraph in student_table.cell(i, j).paragraphs:
            for run in paragraph.runs:
                run.font.name = 'Times New Roman'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
                run.font.size = Pt(12)

add_paragraph('')
add_paragraph('1. Tá»”NG QUAN Vá»€ Äá»€ TÃ€I', bold=True)
add_paragraph('1.1. MÃ´ táº£ Ä‘á» tÃ i')
add_paragraph('- Äá» tÃ i hÆ°á»›ng Ä‘áº¿n xÃ¢y dá»±ng há»‡ thá»‘ng tá»± Ä‘á»™ng thu tháº­p dá»¯ liá»‡u tá»« cÃ¡c nguá»“n máº¡ng xÃ£ há»™i/bÃ¡o Ä‘iá»‡n tá»­, lÃ m sáº¡ch vÄƒn báº£n, phÃ¢n tÃ­ch cáº£m xÃºc vÃ  phÃ¡t hiá»‡n rá»§i ro dÆ° luáº­n theo chá»§ Ä‘á».')
add_paragraph('- Há»‡ thá»‘ng cung cáº¥p dashboard theo dÃµi xu hÆ°á»›ng, thá»‘ng kÃª tá»‰ lá»‡ cáº£m xÃºc (tÃ­ch cá»±c/trung láº­p/tiÃªu cá»±c), cÃ¡c bÃ¬nh luáº­n ná»•i báº­t, vÃ  cÆ¡ cháº¿ cáº£nh bÃ¡o khi vÆ°á»£t ngÆ°á»¡ng tiÃªu cá»±c.')
add_paragraph('- Giáº£i phÃ¡p phá»¥c vá»¥ nhu cáº§u giÃ¡m sÃ¡t truyá»n thÃ´ng, há»— trá»£ nhÃ  quáº£n trá»‹ náº¯m báº¯t dÆ° luáº­n sá»›m vÃ  ra quyáº¿t Ä‘á»‹nh ká»‹p thá»i.')

add_paragraph('1.2. LÃ½ do chá»n Ä‘á» tÃ i')
add_paragraph('- DÆ° luáº­n trÃªn máº¡ng xÃ£ há»™i biáº¿n Ä‘á»™ng nhanh, áº£nh hÆ°á»Ÿng lá»›n Ä‘áº¿n hÃ¬nh áº£nh cÃ¡ nhÃ¢n/tá»• chá»©c.')
add_paragraph('- GiÃ¡m sÃ¡t thá»§ cÃ´ng tá»‘n thá»i gian, khÃ³ tá»•ng há»£p vÃ  phÃ¡t hiá»‡n rá»§i ro sá»›m.')
add_paragraph('- Cáº§n há»‡ thá»‘ng tá»± Ä‘á»™ng hÃ³a thu tháº­p â€“ phÃ¢n tÃ­ch â€“ cáº£nh bÃ¡o Ä‘á»ƒ há»— trá»£ quáº£n trá»‹ truyá»n thÃ´ng.')

add_paragraph('1.3. Má»¥c tiÃªu cá»§a Ä‘á» tÃ i')
add_paragraph('- XÃ¢y dá»±ng há»‡ thá»‘ng giÃ¡m sÃ¡t dÆ° luáº­n theo chá»§ Ä‘á».')
add_paragraph('- Tá»± Ä‘á»™ng thu tháº­p dá»¯ liá»‡u, xá»­ lÃ½ vÃ  phÃ¢n tÃ­ch cáº£m xÃºc.')
add_paragraph('- Cáº£nh bÃ¡o sá»›m khi má»©c Ä‘á»™ tiÃªu cá»±c vÆ°á»£t ngÆ°á»¡ng.')
add_paragraph('- Trá»±c quan hÃ³a dá»¯ liá»‡u qua dashboard.')

add_paragraph('1.4. TÃ­nh má»›i')
add_paragraph('- TÃ­ch há»£p pipeline: crawl â†’ lÃ m sáº¡ch â†’ phÃ¢n tÃ­ch cáº£m xÃºc â†’ cáº£nh bÃ¡o.')
add_paragraph('- TÃ¹y chá»‰nh ngÆ°á»¡ng cáº£nh bÃ¡o theo chá»§ Ä‘á».')
add_paragraph('- Táº­p trung vÃ o ngá»¯ cáº£nh tiáº¿ng Viá»‡t.')

add_paragraph('1.5. TÃ­nh á»©ng dá»¥ng')
add_paragraph('- Phá»¥c vá»¥ giÃ¡m sÃ¡t truyá»n thÃ´ng cho doanh nghiá»‡p/nhÃ£n hÃ ng.')
add_paragraph('- Há»— trá»£ quáº£n lÃ½ khá»§ng hoáº£ng truyá»n thÃ´ng.')
add_paragraph('- CÃ³ thá»ƒ má»Ÿ rá»™ng cho nhiá»u nguá»“n dá»¯ liá»‡u.')

add_paragraph('PhÆ°Æ¡ng phÃ¡p thá»±c hiá»‡n:')
add_paragraph('- Kháº£o sÃ¡t nguá»“n dá»¯ liá»‡u vÃ  yÃªu cáº§u thá»±c táº¿.')
add_paragraph('- Thiáº¿t káº¿ kiáº¿n trÃºc há»‡ thá»‘ng vÃ  mÃ´ hÃ¬nh dá»¯ liá»‡u.')
add_paragraph('- XÃ¢y dá»±ng backend, frontend, module thu tháº­p vÃ  phÃ¢n tÃ­ch.')
add_paragraph('- ÄÃ¡nh giÃ¡ hiá»‡u quáº£ vÃ  hoÃ n thiá»‡n.')

add_paragraph('1.6. Káº¿t quáº£ Ä‘áº§u ra hoáº·c sáº£n pháº©m (náº¿u cÃ³) cá»§a Ä‘á» tÃ i')
add_paragraph('- Há»‡ thá»‘ng web giÃ¡m sÃ¡t dÆ° luáº­n cÃ³ dashboard vÃ  cáº£nh bÃ¡o.')
add_paragraph('- Bá»™ dá»¯ liá»‡u/biá»ƒu Ä‘á»“ thá»‘ng kÃª cáº£m xÃºc vÃ  xu hÆ°á»›ng.')

add_paragraph('2. CÃC Ná»˜I DUNG THá»°C HIá»†N', bold=True)
add_paragraph('Ná»™i dung nghiÃªn cá»©u chÃ­nh:')
add_paragraph('- PhÃ¢n tÃ­ch nhu cáº§u giÃ¡m sÃ¡t dÆ° luáº­n vÃ  quy trÃ¬nh cáº£nh bÃ¡o.')
add_paragraph('- XÃ¢y dá»±ng pipeline thu tháº­p â€“ tiá»n xá»­ lÃ½ â€“ phÃ¢n tÃ­ch â€“ cáº£nh bÃ¡o.')
add_paragraph('- Thiáº¿t káº¿ dashboard hiá»ƒn thá»‹ sá»‘ liá»‡u vÃ  káº¿t quáº£.')

add_paragraph('CÃ´ng nghá»‡ vÃ  phÆ°Æ¡ng lá»±a chá»n:')
add_paragraph('- Backend: FastAPI (Python), SQLAlchemy.')
add_paragraph('- CÆ¡ sá»Ÿ dá»¯ liá»‡u: PostgreSQL (hoáº·c MSSQL).')
add_paragraph('- Frontend: ReactJS + Tailwind CSS.')
add_paragraph('- NLP: MÃ´ hÃ¬nh phÃ¢n tÃ­ch cáº£m xÃºc (PhoBERT/XLM-R), luáº­t phÃ¢n loáº¡i chá»§ Ä‘á».')
add_paragraph('- Crawl: Crawl4AI/RSS/HTML parsing.')

add_paragraph('Chá»©c nÄƒng vÃ  phi chá»©c nÄƒng:')
add_paragraph('- Chá»©c nÄƒng: quáº£n lÃ½ chá»§ Ä‘á», crawl dá»¯ liá»‡u, phÃ¢n tÃ­ch cáº£m xÃºc, thá»‘ng kÃª, cáº£nh bÃ¡o, bÃ¡o cÃ¡o.')
add_paragraph('- Phi chá»©c nÄƒng: hiá»‡u nÄƒng, báº£o máº­t, kháº£ nÄƒng má»Ÿ rá»™ng, giao diá»‡n thÃ¢n thiá»‡n.')

add_paragraph('3. Lá»˜ TRÃŒNH THá»°C HIá»†N VÃ€ CÃC Má»C THá»œI GIAN Dá»° KIáº¾N (THEO THÃNG)', bold=True)

timeline_table = doc.add_table(rows=7, cols=5)
timeline_table.style = 'Table Grid'
headers = ['No.', 'Tiáº¿n trÃ¬nh', 'Thá»i gian', 'Báº¯t Ä‘áº§u', 'Káº¿t thÃºc']
for idx, text in enumerate(headers):
    cell = timeline_table.cell(0, idx)
    cell.text = fix(text)
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.name = 'Times New Roman'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
            run.font.size = Pt(12)

rows = [
    ('1', 'Kháº£o sÃ¡t & thu tháº­p yÃªu cáº§u', 'â€¦', 'â€¦', 'â€¦'),
    ('2', 'Thiáº¿t káº¿ há»‡ thá»‘ng & CSDL', 'â€¦', 'â€¦', 'â€¦'),
    ('3', 'XÃ¢y dá»±ng backend & crawl', 'â€¦', 'â€¦', 'â€¦'),
    ('4', 'XÃ¢y dá»±ng frontend & dashboard', 'â€¦', 'â€¦', 'â€¦'),
    ('5', 'TÃ­ch há»£p NLP & cáº£nh bÃ¡o', 'â€¦', 'â€¦', 'â€¦'),
    ('6', 'Kiá»ƒm thá»­, Ä‘Ã¡nh giÃ¡, bÃ¡o cÃ¡o', 'â€¦', 'â€¦', 'â€¦'),
]

for i, row in enumerate(rows, start=1):
    for j, val in enumerate(row):
        cell = timeline_table.cell(i, j)
        cell.text = fix(val)
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.name = 'Times New Roman'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
                run.font.size = Pt(12)

add_paragraph('4. PHáº M VI VÃ€ GIá»šI Háº N', bold=True)
add_paragraph('Pháº¡m vi: GiÃ¡m sÃ¡t cÃ¡c nguá»“n dá»¯ liá»‡u cÃ´ng khai, phÃ¢n tÃ­ch cáº£m xÃºc tiáº¿ng Viá»‡t, cáº£nh bÃ¡o theo ngÆ°á»¡ng.')
add_paragraph('Giá»›i háº¡n: ChÆ°a xá»­ lÃ½ Ä‘áº§y Ä‘á»§ sarcasm/irony, giá»›i háº¡n theo sá»‘ nguá»“n vÃ  táº§n suáº¥t crawl.')

add_paragraph('5. Káº¾T QUáº¢ Äáº¦U RA', bold=True)
add_paragraph('Sáº£n pháº©m cuá»‘i cÃ¹ng:')
add_paragraph('- Website giÃ¡m sÃ¡t dÆ° luáº­n vá»›i dashboard trá»±c quan.')
add_paragraph('- Chá»©c nÄƒng cáº£nh bÃ¡o khi phÃ¡t hiá»‡n rá»§i ro tiÃªu cá»±c.')

add_paragraph('Giáº£i phÃ¡p ká»¹ thuáº­t:')
add_paragraph('- Kiáº¿n trÃºc client-server, backend FastAPI, frontend ReactJS.')
add_paragraph('- NLP phÃ¢n tÃ­ch cáº£m xÃºc tiáº¿ng Viá»‡t, phÃ¢n loáº¡i chá»§ Ä‘á» theo keyword.')
add_paragraph('- CSDL PostgreSQL/MSSQL.')

add_paragraph('')
add_paragraph('XÃ¡c nháº­n cá»§a                            Äáº¡i diá»‡n nhÃ³m')
add_paragraph('Giáº£ng ViÃªn HÆ°á»›ng Dáº«n                    thá»±c hiá»‡n Ä‘á» tÃ i')
add_paragraph('(KÃ½ vÃ  ghi rÃµ há» tÃªn)                   (KÃ½ vÃ  ghi rÃµ há» tÃªn)')

doc.save(output_path)
print(output_path)
