# Sentiment checkpoints (cục bộ)

Đặt thư mục huấn luyện / export Hugging Face tại đây:

- `phoBERT/` — `backend/config.py` dùng khi thư mục tồn tại.
- `XLM-R/` — tương tự.

**Thứ tự ưu tiên:** `artifacts/sentiment/<tên>` trước; nếu chưa có thì dùng `models/<tên>` ở root repo.

_File nặng_ (`*.safetensors`, …) có thể không có trong Git; copy từ máy huấn luyện hoặc trỏ biến môi trường lên Hugging Face.
