# Biến môi trường (backend)

Mẫu nhanh: xem file `backend/env.sample` (không dùng tên `.env.example` vì pattern `.env.*` trong `.gitignore`).

## YouTube Data API v3 (API chính thức — phù hợp minh chứng đề tài)

Google cung cấp **YouTube Data API v3**: tài liệu [developers.google.com/youtube/v3](https://developers.google.com/youtube/v3).

1. [Google Cloud Console](https://console.cloud.google.com/) → tạo project (hoặc chọn sẵn) → **APIs & Services** → bật **YouTube Data API v3**.
2. Tạo **API key** (hạn chế theo API nếu được, để an toàn production).
3. Trong `backend/.env` hoặc file secrets local:

```env
YOUTUBE_API_KEY=AIza...
```

Tùy chọn — **thu thập bình luận đủ sâu cho giám sát kênh** (mặc định hướng tới ≥100 BL/video khi video có đủ BL công khai):

```env
# Mục tiêu BL mỗi lần quét một video (50–500). Khác PAGE_MONITOR_TARGET_COMMENTS (5–10, dùng cho Facebook/IG/TikTok).
YOUTUBE_MONITOR_TARGET_COMMENTS=100
# Trần tổng BL lấy qua pagination commentThreads.list (100–500 / request).
YOUTUBE_COMMENT_MAX_FETCH=500
# relevance | time — map tham số order của API
YOUTUBE_COMMENT_ORDER=relevance
# Phản hồi (sub-comments): bật chỉ khi chấp nhận thêm quota (mỗi parent ~1 lần comments.list + phân trang)
YOUTUBE_FETCH_REPLIES=false
YOUTUBE_REPLY_MAX_PARENTS=25
YOUTUBE_REPLY_MAX_PER_PARENT=80
YOUTUBE_REPLY_EXTRA_CAP=150
# Chỉ N bình luận đầu chạy ML sentiment trong luồng fetch (còn lại neutral) — tránh timeout khi 100+ BL
YOUTUBE_COMMENT_INLINE_SENTIMENT_LIMIT=120
YOUTUBE_COMMENT_INLINE_EMOTION_LIMIT=80
```

**Quota (tham chiếu tài liệu Google):** mỗi `commentThreads.list` ~**1** unit; mỗi trang tối đa ~100 thread; N trang ≈ N unit. `videos.list` ~1; `comments.list` (lấy replies theo `parentId`) ~1 mỗi request. Sentiment ML trên hàng trăm đoạn văn có thể chậm — vì vậy giới hạn inline sentiment/emotion bằng các biến trên.

4. Ứng dụng: màn **« YouTube & Reddit »** trong frontend (`/listen-youtube-reddit`) — dán URL **kênh** (không phải link một video): `youtube.com/@tenkenh`, `youtube.com/channel/UC...`, `youtube.com/c/...`, `youtube.com/user/...`. Scheduler / «Quét ngay» sẽ đồng bộ **danh sách video gần nhất**, **mô tả**, **bình luận (theo quota)**, rồi chạy **phân loại cảm xúc / đánh giá rủi ro / gợi ý** trên UI chi tiết bài (`/monitor/:pageId`). Trang **Mạng xã hội** (`/monitor`) không còn thêm kênh YouTube mới từ form — chỉ Facebook / Instagram / TikTok.

Quota mặc định ~**10.000 units/ngày**; code đã giới hạn số video mỗi lần quét để tránh hết quota khi demo.

## Demo giám sát Facebook / Instagram / TikTok (`REPUTA_SOCIAL_DEMO_MODE` / `REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY`)

Trên **Page Monitor** (`/monitor`), mặc định **không crawl thật** Facebook / Instagram / TikTok — chỉ **seed** dữ liệu minh họa (15 bài × 50 bình luận/bài, có thể chỉnh trong `social_demo_seed.py`). YouTube & Reddit (trang riêng) vẫn dùng API như cấu hình.

```env
REPUTA_SOCIAL_DEMO_MODE=true
REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY=true
```

- **`REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY`** (mặc định **`true`**): bỏ hẳn luồng crawl HTML/Graph cho FB/IG/TikTok trong scheduler; chỉ seed / giữ demo. Đặt **`false`** chỉ khi bạn tự triển khai crawl/API thật sau này.
- **`REPUTA_SOCIAL_DEMO_MODE`**: giữ `true` cho bản demo; liên quan seed khi thêm nguồn (cùng với logic trên).
- **YouTube / Reddit**: không đi nhánh demo này (YouTube dùng API riêng; Reddit giữ luồng hiện có).
- **Frontend**: badge « Dữ liệu demo » khi `is_demo_data` — không che giấu nguồn minh họa.

**PostgreSQL / DB khác SQLite:** cần thêm cột `is_demo_data BOOLEAN NOT NULL DEFAULT false` trên `monitored_pages` nếu bảng đã tồn tại (SQLite được migrate nhẹ trong `database._migrate_sqlite`).

## Reddit API (OAuth2 application-only)

1. [reddit.com → prefs → apps](https://www.reddit.com/prefs/apps) — tạo ứng dụng (kiểu **script** hoặc **web app** tùy nhu cầu; để đọc public thường dùng **client id + secret**).
2. Đặt trong `backend/.env` (hoặc secrets local):

```env
REDDIT_CLIENT_ID=...
REDDIT_CLIENT_SECRET=...
REDDIT_USER_AGENT=platform:ReputaDemo:1.0 (by /u/yourredditname)
```

`REDDIT_USER_AGENT` **bắt buộc** và phải mô tả rõ app — Reddit chặn request thiếu UA hợp lệ.

3. Thêm nguồn dạng `https://www.reddit.com/r/TenSub` trên màn **YouTube & Reddit**. Hệ thống gọi OAuth `client_credentials`, đọc listing bài **new** (có thể đổi sort trong code), lưu `MonitoredPost` + `PageComment` giống pipeline monitor khác.

4. Giới hạn: sub **private** / bị chặn → 403 hoặc danh sách rỗng; **rate limit** theo Reddit — không scrape HTML để lách API.

## Facebook crawl (Phân tích URL / Crawl4AI)

### Tắt mở Chromium / Chrome cho Facebook (mặc định demo)

- **`REPUTA_FACEBOOK_BROWSER_CRAWL`** — mặc định **`false`**: không chạy subprocess **Crawl4AI** ở chế độ Facebook (`fb`), không dùng nhánh đó trong Page Monitor / crawl URL. Facebook chỉ qua **mbasic** + `FACEBOOK_COOKIE` (requests) hoặc **Graph API**. Đặt **`true`** chỉ khi bạn chủ động chấp nhận Chromium (Crawl4AI).
- **`FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED`** — mặc định **`false`**: không gọi **Playwright** để render bài Facebook (kể cả khi bật Crawl4AI). Cần **`REPUTA_FACEBOOK_BROWSER_CRAWL=true`** *và* **`FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED=true`** *và* **`FACEBOOK_PLAYWRIGHT_FALLBACK_ENABLED=true`** thì fallback Playwright trong pipeline Page Monitor mới chạy.

### Facebook Graph API (khuyến nghị cho Page bạn quản trị)

Crawl HTML (mbasic / Crawl4AI / Playwright) dễ gặp **login wall** hoặc DOM đổi. Với **fanpage của bạn** (hoặc Page bạn có quyền), nên dùng **Graph API**:

1. [Meta for Developers](https://developers.facebook.com/) → tạo App → thêm **Facebook Login** hoặc **Pages** product.
2. **Business verification** / quyền tùy loại App — lấy **Page Access Token** (ưu tiên **long-lived**) với quyền tối thiểu để đọc feed + comment của Page (ví dụ `pages_read_engagement`, `pages_show_list` — đúng theo checklist App Review của Meta).
3. Đặt trong `.env`:  
   - `FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN` — token của **đúng Page** đó.  
   - `FACEBOOK_GRAPH_API_VERSION` — mặc định `v21.0` nếu không set.

Hệ thống sẽ: **ưu tiên** lấy danh sách bài qua `/{page-id}/feed` và bình luận qua `/{post-object-id}/comments` khi token khớp slug Page (ví dụ URL `facebook.com/tenfanpage` khớp `@tenfanpage` hoặc tên Page). **Group / profile.php** vẫn dùng crawl HTML như cũ.

Không thể dùng một token Page để đọc **hết mọi** fanpage khác — Meta không cho phép.

**Fanpage chỉ có URL dạng** `facebook.com/htxnuoilon`:

1. Lấy **Page Access Token** của **đúng Page đó**.
2. Thêm trong Page Monitor URL `https://www.facebook.com/htxnuoilon`.
3. (Khuyến nghị) Thêm whitelist slug cho Graph nếu tên/`username` trên Graph không trùng hẳn vanity URL:

```env
FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN=EAA...
FACEBOOK_GRAPH_ALLOWED_SLUGS=htxnuoilon
```

4. Scheduler / «Quét ngay» sẽ tự đồng bộ feed + comment qua Graph (không phụ thuộc crawler HTML vào được trang public hay không).

Biến tùy chọn `FACEBOOK_GRAPH_RELAX_SLUG_MATCH=true`: bật chỉ khi chỉ có **một** nguồn Facebook và bạn chắc token trùng Page — bằng không có thể lấy nhầm feed.

### Cookie / Playwright (best-effort)

- `FACEBOOK_COOKIE` — chuỗi cookie copy từ trình duyệt (DevTools → Application → Cookies cho `facebook.com`). **Không commit** giá trị thật; đặt trong `backend/.env`, `backend/.env.local`, hoặc file `secrets.local` (đã `.gitignore`).
- `FACEBOOK_STORAGE_STATE` — đường dẫn tới file JSON **storage state** của Playwright (đăng nhập sẵn), tùy chọn thay hoặc bổ sung cookie. File chỉ được coi là “có đăng nhập” khi JSON có **cookies** không rỗng (không phải file `{}` hay placeholder trong repo).
- `PAGE_MONITOR_LOGIN_WALL_C4AI_TIMEOUT` — khi mbasic trả **login_wall** nhưng vẫn thử Crawl4AI (đã có cookie/storage hợp lệ), giới hạn timeout (giây, mặc định **40**) để không chiếm worker ~100s.
- `FACEBOOK_LOGIN_WALL_FAIL_FAST` — `true` thì **không** gọi Crawl4AI sau login_wall mbasic (kể cả có cookie); dùng khi muốn fail-fast tuyệt đối.
- `FACEBOOK_CRAWL_MAX_SCROLL_STEPS` — độ sâu scroll khi crawl Facebook (mặc định trong code).
- `URL_ANALYZER_FB_MAX_SCROLL_STEPS` — nếu > 0, ghi đè số bước scroll **chỉ** cho luồng Phân tích URL (không ảnh hưởng page monitor).
- `URL_ANALYZER_SOCIAL_MAX_SCROLL_STEPS` — độ sâu scroll cho **Instagram/TikTok** trong Crawl4AI (mặc định 72, tối đa ~140 trong subprocess).

Các file env local được load theo thứ tự (biến đã có trong process không bị ghi đè): `backend/.env`, `.env` ở root repo, `.env.local`, `secrets.local`, `backend/.env.local`, `backend/secrets.local`.

## SQLite (`DATABASE_URL` dạng `sqlite:///…`)

- Mặc định **`PAGE_MONITOR_MAX_PARALLEL_WRITES=1`** và **`PAGE_MONITOR_PARALLEL_SOURCE_SCANS=1`**: tránh lỗi `database is locked` khi Page Monitor, autopilot và request HTTP ghi cùng lúc. Có thể tăng (ví dụ `3`) nếu chấp nhận rủi ro lock trở lại.
- Kết nối dùng `timeout` 60s và `PRAGMA busy_timeout=60000`; cập nhật trạng thái quét (`_set_page_scan_state`) có retry lùi dần khi vẫn bị lock.

## AI (tùy chọn)

- `GEMINI_API_KEY` — bật tóm tắt / insight LLM khi có key.
- `GEMINI_MODEL` — model chính (mặc định `gemini-2.0-flash`). Khi báo **429 / quota free tier**, nâng cấp billing trên Google AI Studio hoặc đổi model.
- `GEMINI_FALLBACK_MODEL` — model dự phòng khi model chính trả quota (ví dụ thử model khác tier nếu dự án có quyền).

Lỗi **429 RESOURCE_EXHAUSTED** là giới hạn Google (request/token/phút/ngày), không phải bug app; backend sẽ ghi **warning** và trả fallback rule-based / `insufficient_data` khi LLM không gọi được.

### Daily Digest + Gemini

- `DIGEST_AI_CACHE_SECONDS` — cache JSON digest theo `(user_id, cửa sổ giờ)` để không gọi Gemini mỗi lần GET (mặc định 3600). Thêm `?refresh=true` để bỏ qua cache (vẫn tôn trọng circuit breaker trong `llm_service`).
- `GEMINI_MAX_GENERATE_RETRIES`, `GEMINI_CIRCUIT_FAILURE_THRESHOLD`, `GEMINI_CIRCUIT_OPEN_SECONDS` — backoff / circuit sau nhiều 429 (xem `backend/services/llm_service.py`).
- `GEMINI_QUOTA_BACKOFF_SLEEP` — mặc định **false**: không sleep 40–90s trên thread xử lý request HTTP khi gặp 429 (tránh treo UI). Đặt **true** cho job nền chấp nhận chờ lâu.

API `/digest/daily` trả `ai_available`, `ai_error_code`, `ai_rate_limited`, `next_retry_at`, `ai_notice`, `digest_cache_hit` để frontend hiển thị thông báo thân thiện khi hết quota.

### Auto-Pilot (`CrawlRun`)

Trước đây log **«CrawlRun … bị mất sau run_crawl»** thường do SQLAlchemy 2.x: `Session.query(Model).get(id)` không còn đáng tin sau `commit()` trong luồng khác — scheduler đã chuyển sang `db.expire_all()` + `db.get(CrawlRun, id)`. Nếu ORM vẫn không đọc lại được (hiếm), hệ thống **UPDATE** trực tiếp theo `id` để không để lại trạng thái `running` mồ côi.

- `AUTO_PILOT_MAX_RUN_SECONDS` — khi hết budget, log ghi rõ user id; crawl đã commit trong `run_crawl` không bị rollback.

## Phiên đăng nhập (frontend)

Client axios **không** xóa token khi một API nghiệp vụ trả 401: chỉ redirect `/login` khi **`GET /auth/me`** cũng trả 401 (JWT thật sự không hợp lệ). Xem `frontend/src/services/api.js`.
