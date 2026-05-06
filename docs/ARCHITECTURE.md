# Kiến trúc monorepo (Reputa Demo)

Tài liệu ngắn cho reviewer / bảo vệ: **không thay thế** `DEMO_CHECKLIST.md` hay `backend/README_ENV.md`.

## Thư mục gốc

| Thư mục / file | Vai trò |
|----------------|---------|
| `backend/` | Ứng dụng API: `app.py` (FastAPI), `api/`, `services/`, `utils/`, `nlp/`, ORM `models.py`, `schemas.py` |
| `frontend/` | SPA React + Vite; `npm run dev` / `npm run build` |
| `scripts/` | Seed (`seed_demo.py`), tiện ích huấn luyện/gỡ lỗi; **không** nhét logic runtime bắt buộc |
| `scripts/backend_dev/` | Script thử từng phần (trước: `backend/test_*.py`) — **không** chạy bởi pytest mặc định |
| `alembic/` + `alembic.ini` | Migration DB |
| `artifacts/sentiment/` | Checkpoint PhoBERT / XLM-R cục bộ (nặng; có thể không commit) |
| `models/` (legacy) | Vị trí cũ cho weight; vẫn hỗ trợ nếu tồn tại (xem `backend/config.py`) |
| `Báo cáo đồ án/` | Tài liệu luận văn / export — không dùng runtime |
| `archive/` | File debug / mẫu output cũ, giữ lịch sử nhưng tránh lẫn root |

## Entrypoint chạy

- **Uvicorn:** từ root repo: `python -m uvicorn backend.app:app --host 0.0.0.0 --port 8001` (xem `start-backend.bat`).
- **Vite:** trong `frontend/`, port `3000` (`vite.config.js`).

## Phân tách “ORM” vs “trọng số ML”

- **ORM / bảng DB:** `backend/models.py` (SQLAlchemy).
- **File model huấn luyện (weights):** `artifacts/sentiment/*` (hoặc legacy `models/*`), không nhầm với ORM `backend/models.py`. Load qua `SENTIMENT_MODEL_*` trong `backend/config.py`.

## Kiểm thử

- Pytest: `backend/tests/` — ví dụ `python -m pytest backend/tests/ -q`.
- Script dev: chạy tay `python scripts/backend_dev/devcheck_....py` khi cần.
