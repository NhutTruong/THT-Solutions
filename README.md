# THT Solutions - Hệ thống giám sát dư luận số

Đây là đồ án chuyên ngành Khoa học Máy tính, triển khai một nền tảng giám sát thông tin đa nguồn (báo điện tử, mạng xã hội, YouTube, Reddit), phân tích cảm xúc tiếng Việt, cảnh báo rủi ro và hỗ trợ hỏi đáp RAG cho nhu cầu vận hành truyền thông.

Repository được tổ chức theo mô hình monorepo:
- `backend/`: FastAPI + SQLAlchemy + dịch vụ xử lý dữ liệu
- `frontend/`: React + Vite + Tailwind CSS
- `scripts/`: script tiện ích cho seed dữ liệu, kiểm thử nhanh, hỗ trợ vận hành

## 1) Mục tiêu và phạm vi

### Mục tiêu chính
- Thu thập dữ liệu từ nhiều nguồn, có thể chạy theo lịch hoặc chạy thủ công.
- Chuẩn hóa dữ liệu bài viết và bình luận về một cấu trúc chung.
- Phân tích cảm xúc, tổng hợp tín hiệu và phát hiện nguy cơ truyền thông.
- Cung cấp dashboard trực quan, theo dõi chủ đề, và hội thoại RAG có kiểm soát.

### Phạm vi chức năng
- Giám sát tin tức theo chủ đề và nguồn báo.
- Page Monitor cho nguồn xã hội (chế độ demo và chế độ API thật tùy cấu hình).
- Chỉ báo cảnh báo và tổng hợp Daily Digest.
- Truy vấn hội thoại ngữ nghĩa dựa trên tri thức thu thập được.

## 2) Kiến trúc hệ thống

### Công nghệ sử dụng
- Backend: FastAPI, SQLAlchemy, Alembic, Pydantic Settings
- Frontend: React, Vite, Axios, Tailwind CSS
- Cơ sở dữ liệu: SQLite (mặc định), có thể mở rộng DB khác
- AI/ML: Gemini API (tùy chọn), PhoBERT/XLM-R cho sentiment

### Cấu trúc thư mục chính
- `backend/api/`: định nghĩa API endpoint theo nghiệp vụ
- `backend/services/`: tầng xử lý nghiệp vụ và tích hợp bên ngoài
- `backend/utils/`: tiện ích crawl, chuẩn hóa và heuristic
- `backend/tests/`: bộ kiểm thử tự động với pytest
- `frontend/src/pages/`: các màn hình chức năng
- `frontend/src/components/`: thành phần UI tái sử dụng
- `docs/ARCHITECTURE.md`: mô tả kiến trúc và ranh giới module

## 3) Yêu cầu môi trường

### Công cụ cần cài
- Python 3.10+
- Node.js 18+ và npm
- Git

### Hệ điều hành hỗ trợ
- Windows (đã có script chạy nhanh)
- Có thể chạy trên Linux/macOS bằng lệnh tương đương

## 4) Hướng dẫn cài đặt

### Cài đặt nhanh trên Windows
1. Chạy `install.bat` để:
   - Tạo môi trường ảo Python
   - Cài dependencies backend từ `requirements.txt`
   - Cài dependencies frontend trong `frontend/`
2. Chạy `start.bat` để khởi động đồng thời backend + frontend

### Chạy riêng từng phần
- Chỉ backend: `start-backend.bat`
- Chỉ frontend: `start-frontend.bat`

### Cách chạy bằng PowerShell
- Chạy `.\setup.ps1` (bao gồm migration DB)

## 5) Cấu hình biến môi trường

1. Sao chép file mẫu:
   - Từ `backend/env.sample`
   - Thành `backend/.env`
2. Tùy nhu cầu, có thể đặt thêm `.env.local` hoặc `secrets.local` (đã được ignore).
3. Chi tiết toàn bộ biến cấu hình: xem `backend/README_ENV.md`.

Lưu ý quan trọng:
- Không commit API key/token thật lên git.
- Luôn kiểm tra file `.gitignore` trước khi push.

## 6) Cơ sở dữ liệu và migration

### Mặc định
- Dự án dùng SQLite, file DB được tạo trong quá trình chạy.

### Migration
- Chạy tại thư mục gốc repo:
  - `alembic upgrade head`

### Lưu ý vận hành
- Các file runtime như `*.db-wal`, `*.db-shm` không nên commit.
- Hệ thống đã có cấu hình giảm lỗi lock trên SQLite cho Page Monitor.

## 7) Mô hình AI/Sentiment

### Vị trí chuẩn khuyến nghị
- `artifacts/sentiment/phoBERT`
- `artifacts/sentiment/XLM-R`

### Tương thích vị trí cũ
- `models/phoBERT`
- `models/XLM-R`

Nếu không có checkpoint cục bộ, hệ thống sẽ fallback theo cấu hình model mặc định.

## 8) Chạy hệ thống sau khi cài đặt

### Endpoint mặc định
- Backend: `http://127.0.0.1:8001`
- Swagger: `http://127.0.0.1:8001/docs`
- Frontend: `http://localhost:3000`

### Luồng kiểm tra nhanh
1. Mở frontend và đăng nhập.
2. Tạo/chọn chủ đề theo dõi.
3. Chạy crawl thử và kiểm tra dữ liệu đổ về dashboard.
4. Kiểm tra Daily Digest và RAG chat.

## 9) Kiểm thử

### Backend tests
- Chạy:
  - `python -m pytest backend/tests/ -q`

### Frontend build test
- Chạy trong thư mục `frontend/`:
  - `npm run build`

### Script kiểm tra nhanh
- Sử dụng các script trong `scripts/backend_dev/` để kiểm thử từng thành phần riêng lẻ.

## 10) Đóng gói và triển khai

### Môi trường demo/bảo vệ đồ án
- Ưu tiên SQLite để triển khai gọn nhẹ.
- Bật/tắt các tích hợp nặng (Facebook crawl, YouTube comments...) qua biến môi trường.
- Sử dụng `DEMO_CHECKLIST.md` để kiểm tra đủ kịch bản trình bày.

### Khuyến nghị production
- Chuyển sang PostgreSQL.
- Thiết lập reverse proxy và HTTPS.
- Tách scheduler/background worker rõ ràng.
- Áp dụng giám sát log tập trung và cảnh báo lỗi theo ngưỡng.

## 11) Bảo mật và quản trị vận hành

- Không đưa khóa bí mật vào repository.
- Giới hạn quyền API key theo nguyên tắc tối thiểu.
- Bật logging đầy đủ cho endpoint quan trọng.
- Cấu hình circuit breaker/retry hợp lý cho API bên thứ ba.

## 12) Tài liệu liên quan

- Kiến trúc hệ thống: `docs/ARCHITECTURE.md`
- Checklist demo: `DEMO_CHECKLIST.md`
- Biến môi trường backend: `backend/README_ENV.md`
- Mô tả artifacts sentiment: `artifacts/sentiment/README.md`

## 13) Định hướng mở rộng

- Mở rộng bộ phân loại cảm xúc theo lĩnh vực chuyên biệt.
- Tăng độ chính xác bằng pipeline đánh giá chất lượng dữ liệu crawl.
- Bổ sung đánh giá định lượng cho cảnh báo theo thời gian thực.
- Tối ưu hiệu năng cho tải lớn và đa tenant.

---

Nếu bạn muốn, có thể tách thêm một bản `README_EN.md` tiếng Anh song song để dùng nộp hội đồng hoặc công bố mã nguồn cho reviewer quốc tế.
