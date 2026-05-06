# File từng ở root nhưng không dùng bởi quy trình `install.bat` / `start.bat`

- `root-package*.json`: bản npm lẻ không gắn với `frontend/package.json`; giữ trong archive để không nhầm với SPA chính.
- `models.zip`: gói nén checkpoint (tuỳ môi trường); không là entrypoint runtime.
