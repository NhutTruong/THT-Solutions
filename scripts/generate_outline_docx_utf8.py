from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
import os

output_path = r"D:\Reputa-Demo\docs\De_cuong_chi_tiet_KLTN_K27_giam_sat_du_luan_final.docx"
os.makedirs(os.path.dirname(output_path), exist_ok=True)


def set_run_font(run, size=12, bold=False):
    run.bold = bold
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    run.font.size = Pt(size)


def add_paragraph(doc, text, bold=False, center=False):
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_run_font(run, bold=bold)
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


doc = Document()

style = doc.styles["Normal"]
style.font.name = "Times New Roman"
style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
style.font.size = Pt(12)

header_lines = [
    "SCA-Khoa Công Nghệ Thông Tin                                             SCA.ITF/BM-KLTN01",
    "TRƯỜNG KHOA HỌC MÁY TÍNH & TRÍ TUỆ NHÂN TẠO",
    "KHOA CÔNG NGHỆ THÔNG TIN",
    "Ngành Công Nghệ Phần Mềm",
    "",
]
for line in header_lines:
    add_paragraph(doc, line)

add_paragraph(doc, "ĐỀ CƯƠNG CHI TIẾT", bold=True, center=True)

add_paragraph(doc, "Tên đề tài: XÂY DỰNG HỆ THỐNG GIÁM SÁT VÀ CẢNH BÁO DƯ LUẬN TRÊN MẠNG XÃ HỘI")
add_paragraph(doc, "Tên đề tài Tiếng Anh: Social Media Public Opinion Monitoring and Alerting System")
add_paragraph(doc, "Giảng viên hướng dẫn: ........................................    Đơn vị: ........................................")
add_paragraph(doc, "Thời gian thực hiện: .......... (tháng)")
add_paragraph(doc, "Ngày bắt đầu: ....../....../......    Ngày kết thúc: ....../....../......")
add_paragraph(doc, "Sinh viên/Nhóm thực hiện: ........................................")

student_table = doc.add_table(rows=6, cols=6)
student_table.style = "Table Grid"
headers = ["TT", "Họ và tên sinh viên", "Mã số sinh viên", "Số điện thoại", "Địa chỉ e-mail", "Vai trò"]
for idx, text in enumerate(headers):
    cell = student_table.cell(0, idx)
    cell.text = text
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            set_run_font(run)

for i in range(1, 6):
    student_table.cell(i, 0).text = str(i)
    if i == 1:
        student_table.cell(i, 5).text = "Nhóm trưởng"
    for j in range(6):
        for paragraph in student_table.cell(i, j).paragraphs:
            for run in paragraph.runs:
                set_run_font(run)

add_paragraph(doc, "")
add_paragraph(doc, "1. TỔNG QUAN VỀ ĐỀ TÀI", bold=True)
add_paragraph(doc, "1.1. Mô tả đề tài")
add_paragraph(doc, "- Đề tài hướng đến xây dựng hệ thống tự động thu thập dữ liệu từ các nguồn mạng xã hội/báo điện tử, làm sạch văn bản, phân tích cảm xúc và phát hiện rủi ro dư luận theo chủ đề.")
add_paragraph(doc, "- Hệ thống cung cấp dashboard theo dõi xu hướng, thống kê tỉ lệ cảm xúc (tích cực/trung lập/tiêu cực), các bình luận nổi bật, và cơ chế cảnh báo khi vượt ngưỡng tiêu cực.")
add_paragraph(doc, "- Giải pháp phục vụ nhu cầu giám sát truyền thông, hỗ trợ nhà quản trị nắm bắt dư luận sớm và ra quyết định kịp thời.")

add_paragraph(doc, "1.2. Lý do chọn đề tài")
add_paragraph(doc, "- Dư luận trên mạng xã hội biến động nhanh, ảnh hưởng lớn đến hình ảnh cá nhân/tổ chức.")
add_paragraph(doc, "- Giám sát thủ công tốn thời gian, khó tổng hợp và phát hiện rủi ro sớm.")
add_paragraph(doc, "- Cần hệ thống tự động hóa thu thập – phân tích – cảnh báo để hỗ trợ quản trị truyền thông.")

add_paragraph(doc, "1.3. Mục tiêu của đề tài")
add_paragraph(doc, "- Xây dựng hệ thống giám sát dư luận theo chủ đề.")
add_paragraph(doc, "- Tự động thu thập dữ liệu, xử lý và phân tích cảm xúc.")
add_paragraph(doc, "- Cảnh báo sớm khi mức độ tiêu cực vượt ngưỡng.")
add_paragraph(doc, "- Trực quan hóa dữ liệu qua dashboard.")

add_paragraph(doc, "1.4. Tính mới")
add_paragraph(doc, "- Tích hợp pipeline: crawl → làm sạch → phân tích cảm xúc → cảnh báo.")
add_paragraph(doc, "- Tùy chỉnh ngưỡng cảnh báo theo chủ đề.")
add_paragraph(doc, "- Tập trung vào ngữ cảnh tiếng Việt.")

add_paragraph(doc, "1.5. Tính ứng dụng")
add_paragraph(doc, "- Phục vụ giám sát truyền thông cho doanh nghiệp/nhãn hàng.")
add_paragraph(doc, "- Hỗ trợ quản lý khủng hoảng truyền thông.")
add_paragraph(doc, "- Có thể mở rộng cho nhiều nguồn dữ liệu.")

add_paragraph(doc, "Phương pháp thực hiện:")
add_paragraph(doc, "- Khảo sát nguồn dữ liệu và yêu cầu thực tế.")
add_paragraph(doc, "- Thiết kế kiến trúc hệ thống và mô hình dữ liệu.")
add_paragraph(doc, "- Xây dựng backend, frontend, module thu thập và phân tích.")
add_paragraph(doc, "- Đánh giá hiệu quả và hoàn thiện.")

add_paragraph(doc, "1.6. Kết quả đầu ra hoặc sản phẩm (nếu có) của đề tài")
add_paragraph(doc, "- Hệ thống web giám sát dư luận có dashboard và cảnh báo.")
add_paragraph(doc, "- Bộ dữ liệu/biểu đồ thống kê cảm xúc và xu hướng.")

add_paragraph(doc, "2. CÁC NỘI DUNG THỰC HIỆN", bold=True)
add_paragraph(doc, "Nội dung nghiên cứu chính:")
add_paragraph(doc, "- Phân tích nhu cầu giám sát dư luận và quy trình cảnh báo.")
add_paragraph(doc, "- Xây dựng pipeline thu thập – tiền xử lý – phân tích – cảnh báo.")
add_paragraph(doc, "- Thiết kế dashboard hiển thị số liệu và kết quả.")

add_paragraph(doc, "Công nghệ và phương lựa chọn:")
add_paragraph(doc, "- Backend: FastAPI (Python), SQLAlchemy.")
add_paragraph(doc, "- Cơ sở dữ liệu: PostgreSQL (hoặc MSSQL).")
add_paragraph(doc, "- Frontend: ReactJS + Tailwind CSS.")
add_paragraph(doc, "- NLP: Mô hình phân tích cảm xúc (PhoBERT/XLM-R), luật phân loại chủ đề.")
add_paragraph(doc, "- Crawl: Crawl4AI/RSS/HTML parsing.")

add_paragraph(doc, "Chức năng và phi chức năng:")
add_paragraph(doc, "- Chức năng: quản lý chủ đề, crawl dữ liệu, phân tích cảm xúc, thống kê, cảnh báo, báo cáo.")
add_paragraph(doc, "- Phi chức năng: hiệu năng, bảo mật, khả năng mở rộng, giao diện thân thiện.")

add_paragraph(doc, "3. LỘ TRÌNH THỰC HIỆN VÀ CÁC MỐC THỜI GIAN DỰ KIẾN (THEO THÁNG)", bold=True)

timeline_table = doc.add_table(rows=7, cols=5)
timeline_table.style = "Table Grid"
headers = ["No.", "Tiến trình", "Thời gian", "Bắt đầu", "Kết thúc"]
for idx, text in enumerate(headers):
    cell = timeline_table.cell(0, idx)
    cell.text = text
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            set_run_font(run)

rows = [
    ("1", "Khảo sát & thu thập yêu cầu", "…", "…", "…"),
    ("2", "Thiết kế hệ thống & CSDL", "…", "…", "…"),
    ("3", "Xây dựng backend & crawl", "…", "…", "…"),
    ("4", "Xây dựng frontend & dashboard", "…", "…", "…"),
    ("5", "Tích hợp NLP & cảnh báo", "…", "…", "…"),
    ("6", "Kiểm thử, đánh giá, báo cáo", "…", "…", "…"),
]

for i, row in enumerate(rows, start=1):
    for j, val in enumerate(row):
        cell = timeline_table.cell(i, j)
        cell.text = val
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_run_font(run)

add_paragraph(doc, "4. PHẠM VI VÀ GIỚI HẠN", bold=True)
add_paragraph(doc, "Phạm vi: Giám sát các nguồn dữ liệu công khai, phân tích cảm xúc tiếng Việt, cảnh báo theo ngưỡng.")
add_paragraph(doc, "Giới hạn: Chưa xử lý đầy đủ sarcasm/irony, giới hạn theo số nguồn và tần suất crawl.")

add_paragraph(doc, "5. KẾT QUẢ ĐẦU RA", bold=True)
add_paragraph(doc, "Sản phẩm cuối cùng:")
add_paragraph(doc, "- Website giám sát dư luận với dashboard trực quan.")
add_paragraph(doc, "- Chức năng cảnh báo khi phát hiện rủi ro tiêu cực.")

add_paragraph(doc, "Giải pháp kỹ thuật:")
add_paragraph(doc, "- Kiến trúc client-server, backend FastAPI, frontend ReactJS.")
add_paragraph(doc, "- NLP phân tích cảm xúc tiếng Việt, phân loại chủ đề theo keyword.")
add_paragraph(doc, "- CSDL PostgreSQL/MSSQL.")

add_paragraph(doc, "")
add_paragraph(doc, "Xác nhận của                            Đại diện nhóm")
add_paragraph(doc, "Giảng Viên Hướng Dẫn                    thực hiện đề tài")
add_paragraph(doc, "(Ký và ghi rõ họ tên)                   (Ký và ghi rõ họ tên)")

doc.save(output_path)
print(output_path)
