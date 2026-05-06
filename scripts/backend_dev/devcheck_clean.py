import sys
sys.path.insert(0, 'd:/Reputa-Demo')

from backend.utils.text_processing import clean_article_text

text = """KHÔNG KHÍ LẠNH LẠI ĐANG XUỐNG, CẢNH BÁO GIÔNG LỐC, MƯA ĐÁ Ở BẮC BỘ
Hiện nay (02/4), một bộ phận không khí lạnh yếu từ phía Bắc đang di chuyển xuống. Dự báo khoảng chiều tối mai, sẽ ảnh hưởng đến thời tiết Bắc Bộ.
Cảnh báo do ảnh hưởng của không khí lạnh kèm rãnh áp thấp, từ chiều tối 03/4 đến sáng sớm 04/4, Bắc Bộ (trừ Điện Biên, Lai Châu) có mưa giông rải rác.
Lượng mưa phổ biến 10–20mm. Cục bộ có nơi trên 40mm.
Trong mưa giông nguy cơ cao kèm theo: Lốc, sét, mưa đá, gió giật mạnh.
Ngoài ra, mưa lớn cục bộ có khả năng gây ra sạt lở đất trên sườn dốc và ngập úng tại các vùng trũng, thấp.
Sáng nay tại xã Co Mạ (Sơn La), sau mưa lớn, một tảng đá từ sườn núi đã lăn xuống khuôn viên trụ sở, làm hư hỏng ô tô. Rất may không có thiệt hại về người.
Qúy vị thường xuyên theo dõi diễn biến thời tiết, chủ động kiểm tra khu vực xung quanh nhà ở. Khi phát hiện các dấu hiệu bất thường như nứt đất, đá rời, cây nghiêng… cần kịp thời báo cho chính quyền xã và di dời ngay.
Dự báo thời tiết VTV's post"""

print("CLEANED:")
print(repr(clean_article_text(text)))
