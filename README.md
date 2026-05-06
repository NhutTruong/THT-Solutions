# Reputa Demo

Monorepo: FastAPI backend (`backend/`) + React/Vite frontend (`frontend/`). Chạy từ **thư mục gốc repo** (để `import backend` và Alembic hoạt động đúng).

## Chạy nhanh (Windows)

1. **Cài đặt:** `install.bat` — tạo `venv`, `pip install -r requirements.txt`, `npm install` trong `frontend/`.
2. **Khởi động:** `start.bat` — backend `http://127.0.0.1:8001`, frontend `http://localhost:3000`, OpenAPI `http://127.0.0.1:8001/docs`.
3. **Chỉ API:** `start-backend.bat`  
4. **Chỉ giao diện:** `start-frontend.bat`

PowerShell tương đương: `.\setup.ps1` (có bước `alembic upgrade head`).

## Biến môi trường

- Sao chép `backend/env.sample` → `backend/.env` (hoặc `.env` ở root — xem thứ tự load trong `backend/config.py`).
- Chi tiết: `backend/README_ENV.md`.

## Cơ sở dữ liệu

- Mặc định SQLite (`reputa.db` tạo khi chạy). Migration: `alembic upgrade head` (từ root, cùng `alembic.ini`).

## Trọng số sentiment (PhoBERT / XLM-R)

- **Chuẩn:** `artifacts/sentiment/phoBERT`, `artifacts/sentiment/XLM-R` (xem `docs/ARCHITECTURE.md` và `artifacts/sentiment/README.md`).
- **Tương thích cũ:** nếu chưa đổi chỗ, đặt tại `models/phoBERT` và `models/XLM-R` — `backend/config.py` vẫn tự đọc (ưu tiên thư mục nào **tồn tại** trước).

Nếu không có checkpoint cục bộ, backend dùng tên Hugging Face mặc định / biến môi trường (`SENTIMENT_MODEL_*`).

## Kiến trúc & checklist demo

- `docs/ARCHITECTURE.md` — sơ đồ thư mục và ranh giới module.
- `DEMO_CHECKLIST.md` — kịch bản bảo vệ / demo.

## Script phát triển

- Thử API / crawl một lần: `scripts/backend_dev/` (file `devcheck_*.py`, trước đây nằm lẫn trong `backend/`).
