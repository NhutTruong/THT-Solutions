# Kiểm thử thủ công — Giám sát Mạng Xã Hội (Page Monitor)

Tài liệu để xác nhận **first-run** (~2 phút), diagnostics, crawl thật và gói AI — **không** commit secret (cookie chỉ phía server / `.env` gitignored).

## 1. Chuẩn bị

1. **Backend** (từ thư mục repo):

   ```bash
   cd backend
   python -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8001
   ```

   (Điều chỉnh module path nếu project dùng `app:app` trực tiếp.)

2. **Frontend** (terminal khác):

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

3. **Crawl4AI / Playwright**: cài đủ dependency theo `backend` (thường có `playwright install` nếu README yêu cầu).

4. **Biến môi trường first-run & song song** (tuỳ chọn, trong `backend/.env`):

   - `PAGE_MONITOR_FIRST_RUN_LOCK_WAIT_SECONDS` — mặc định **90** (đợi chiếm slot crawl).
   - `PAGE_MONITOR_FIRST_RUN_SCAN_SECONDS` — tham chiếu ngân sách quét (**120**).
   - `PAGE_MONITOR_INITIAL_SCAN_BUDGET_SECONDS` — mặc định **120**.
   - **`PAGE_MONITOR_MAX_PARALLEL_WRITES`** — số job crawl được **chạy đồng thời** (semaphore), mặc định **3** → giảm xếp hàng `writer_busy`.
   - **`PAGE_MONITOR_PARALLEL_SOURCE_SCANS`** — số worker trong **một tick scheduler**, mặc định **3** → nhiều fanpage được quét song song.
   - **`PAGE_MONITOR_SOCIAL_MAX_SCROLL_STEPS`** — độ sâu scroll Crawl4AI cho **Instagram/TikTok** profile (mặc định **96**, tối đa ~165 trong runner) — giúp lazy-load thêm video/bài.

5. Đăng nhập app, mở **Giám sát Mạng Xã Hội** (`/monitor`).

## 2. SLA first-run (~2 phút hoặc lỗi rõ)

Trong **2 phút** sau khi thêm URL và bấm **Bắt đầu theo dõi**, một trong các kết quả sau phải xảy ra:

| Kết quả | Dấu hiệu UI / API |
|---------|-------------------|
| **Đạt** | `total_posts ≥ 1` và/hoặc toast « Đã lấy được bài đầu tiên » — mở **Chi tiết** để xem bài thật. |
| **Partial có lý do** | `scan_status = partial`, có `last_error_code` (ví dụ `writer_busy`, `parser_failed`, `profile_metadata_only`) + **copy gợi ý** trên thẻ. |
| **Failed rõ** | `failed` + `scan_message` + mã lỗi — không im lặng. |

**`writer_busy`**: sau first-run đặt **partial** + `finished` (không treo pending vô hạn); UI gợi ý **Quét ngay** sau vài giây.

## 3. Thêm ba nguồn mẫu (URL **public**)

| Nền tảng   | Loại URL        | Định dạng |
|-----------|-----------------|-----------|
| Facebook  | Fanpage public  | `https://www.facebook.com/<page_username>` |
| Instagram | Profile public  | `https://www.instagram.com/<username>/` |
| TikTok    | Kênh public     | `https://www.tiktok.com/@<handle>` |

Sau khi thêm từng nguồn, kiểm tra trên card:

- Trạng thái **Đang lấy bài/video mới nhất (first-run…)** khi đang chờ.
- `scan_status`, `health_status`, `last_error_code`
- `Quét cuối`, `Crawl OK gần nhất`, `Thời lượng crawl`
- `Tổng bài lưu / lần quét`

Bấm **Chi tiết**: diagnostics + khối **AI Social Monitor** (khi đã có ≥1 bài và có `GEMINI_API_KEY`).

## 4. API AI (không chặn crawl)

Sau khi có bài trong DB:

```http
GET /api/v1/monitor/pages/{page_id}/ai-insights
```

Trả JSON gói trust brief / why posts / risk / comment intel / reply assistant (hoặc `insufficient_data`).

## 5. Crawl lại ngay

Nếu vừa gặp `writer_busy` hoặc chưa có bài: **Quét ngay** sau vài giây.

## 6. Script kiểm tra API (JWT qua biến môi trường)

- Windows: `scripts/e2e_page_monitor_check.ps1` — `$env:E2E_PAGE_MONITOR_TOKEN`
- Bash: `scripts/e2e_page_monitor_check.sh` — `export E2E_PAGE_MONITOR_TOKEN` (cần `jq`).

## 7. Ghi nhận kết quả (mẫu)

| URL đã thử | Trong 2 phút | `total_posts` | `scan_status` | `last_error_code` | Ghi chú |
|------------|----------------|---------------|---------------|---------------------|---------|
| …          | Có / Không     | …             | …             | …                   | …       |

Điền sau mỗi lần regression.

## 8. Kỳ vọng tổng quát (2–5 phút tuỳ máy và rate limit)

Với **một** fanpage FB + **một** IG + **một** TikTok **public**, trong ~2–5 phút sau khi thêm nguồn hoặc **Quét ngay**:

| Nền tảng | Đạt | Hoặc lỗi rõ (không im lặng) |
|---------|-----|---------------------------|
| Facebook | ≥1 bài trong DB + ảnh/link (nếu crawler đọc được feed) | `no_public_posts_found`, `discover_failed`, `needs_cookie` — xem ô trạng thái + gợi ý cookie/storage |
| Instagram | ≥1 post/reel có caption hoặc ảnh | `login_required`, `parser_failed` |
| TikTok | ≥1 video hoặc thumbnail | `profile_metadata_only` — feed chưa vào HTML |

**Giới hạn không thể code hóa hoàn toàn**: tường đăng nhập, challenge IG, TikTok chỉ trả metadata kênh, Meta chặn bot → cần cookie/session/proxy hoặc nguồn khác.

**Media UI**: trong **Chi tiết trang**, mỗi dòng bài có thumbnail (từ `media_items` hoặc `image_urls`); **Chi tiết bài** có gallery ảnh + nút mở video/permalink TikTok/Facebook khi có.
