"""
Cấu hình cho Reputa Demo
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings

# Load .env file (optional local overrides — never commit secrets)
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = Path(__file__).resolve().parent


def _db_url_uses_sqlite() -> bool:
    return "sqlite" in (os.getenv("DATABASE_URL", "sqlite:///./reputa.db") or "").lower()


# override=True: file .env của project có quyền cao hơn biến môi trường OS (tránh GEMINI_* cũ “kẹt” sau khi đổi key trong backend/.env).
# Thứ tự từ chung → riêng: file sau ghi đè file trước; secrets.local cuối cùng.
for _env in (
    REPO_ROOT / ".env",
    REPO_ROOT / ".env.local",
    REPO_ROOT / "secrets.local",
    _BACKEND_DIR / ".env",
    _BACKEND_DIR / ".env.local",
    _BACKEND_DIR / "secrets.local",
):
    if _env.exists():
        load_dotenv(_env, encoding="utf-8-sig", override=True)

# FACEBOOK_COOKIE / GEMINI_API_KEY / … — set via env or backend/.env.local (gitignored). Do not hardcode.


def _has_usable_hf_weights(d: Path) -> bool:
    """Thư mục có config + trọng số (safetensors/pytorch) — tránh chọn folder rỗng."""
    if not d.is_dir():
        return False
    if not (d / "config.json").is_file():
        return False
    return bool(
        list(d.glob("model.safetensors"))
        or list(d.glob("pytorch_model.bin"))
        or list(d.glob("model.bin"))
    )


def _sentiment_weight_dir(leaf: str) -> Path:
    """Ưu tiên checkpoint dùng được: artifacts/sentiment/<leaf> rồi tới models/<leaf>."""
    primary = REPO_ROOT / "artifacts" / "sentiment" / leaf
    legacy = REPO_ROOT / "models" / leaf
    if _has_usable_hf_weights(primary):
        return primary
    if _has_usable_hf_weights(legacy):
        return legacy
    if primary.exists():
        return primary
    if legacy.exists():
        return legacy
    return legacy


LOCAL_PHOBERT = _sentiment_weight_dir("phoBERT")
LOCAL_XLMR = _sentiment_weight_dir("XLM-R")


def sentiment_local_checkpoint_status() -> dict[str, Any]:
    """Cho API / health — đường dẫn đang resolve + từng vị trí phổ biến có hợp lệ không."""
    def _one(leaf: str) -> dict[str, Any]:
        art = REPO_ROOT / "artifacts" / "sentiment" / leaf
        leg = REPO_ROOT / "models" / leaf
        resolved = _sentiment_weight_dir(leaf)
        return {
            "active_path": str(resolved),
            "active_usable": _has_usable_hf_weights(resolved),
            "artifacts_path": str(art),
            "artifacts_usable": _has_usable_hf_weights(art),
            "models_path": str(leg),
            "models_usable": _has_usable_hf_weights(leg),
        }

    return {"phoBERT": _one("phoBERT"), "XLM-R": _one("XLM-R")}
DEFAULT_CRAWL4AI_PYTHON = REPO_ROOT.parent / "crawl4ai-main" / ".venv" / "Scripts" / "python.exe"


class Settings(BaseSettings):
    """Application settings"""
    APP_ENV: str = (os.getenv("APP_ENV", "prod") or "prod").lower()
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_LEVEL_AUTOPILOT: str = os.getenv("LOG_LEVEL_AUTOPILOT", "INFO")
    LOG_LEVEL_PAGE_MONITOR: str = os.getenv("LOG_LEVEL_PAGE_MONITOR", "INFO")
    LOG_LEVEL_HTTPX: str = os.getenv("LOG_LEVEL_HTTPX", "WARNING")
    LOG_LEVEL_GOOGLE_GENAI: str = os.getenv("LOG_LEVEL_GOOGLE_GENAI", "WARNING")
    LOG_LEVEL_APSCHEDULER: str = os.getenv("LOG_LEVEL_APSCHEDULER", "WARNING")
    
    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "sqlite:///./reputa.db"
    )
    
    # Security
    SECRET_KEY: str = os.getenv(
        "SECRET_KEY",
        "your-secret-key-change-in-production"
    )
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30 * 24 * 60  # 30 days
    
    # API
    API_V1_PREFIX: str = "/api/v1"
    # CORS
    # Dev: allow local ports; optional "*" to avoid preflight 400
    CORS_ORIGINS: list = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "*",  # allow all origins (dev)
    ]
    
    # AI Models
    SENTIMENT_MODEL: str = os.getenv(
        "SENTIMENT_MODEL",
        str(LOCAL_PHOBERT) if LOCAL_PHOBERT.exists() else "NlpHUST/bert-base-vietnamese-sentiment"
    )
    # Optional multi-model paths (PhoBERT / XLM-R)
    SENTIMENT_MODEL_PHOBERT: str = os.getenv(
        "PHOBERT_MODEL",
        str(LOCAL_PHOBERT) if LOCAL_PHOBERT.exists() else os.getenv("SENTIMENT_MODEL", "NlpHUST/bert-base-vietnamese-sentiment")
    )
    SENTIMENT_MODEL_XLMR: str = os.getenv(
        "XLMR_MODEL",
        str(LOCAL_XLMR) if LOCAL_XLMR.exists() else os.getenv("SENTIMENT_MODEL", "xlm-roberta-base")
    )
    SENTIMENT_MODEL_DEFAULT: str = os.getenv("SENTIMENT_MODEL_DEFAULT", "phobert")
    DEVICE: str = os.getenv("DEVICE", "cpu")  # cpu or cuda
    SENTIMENT_MAX_LENGTH: int = int(os.getenv("SENTIMENT_MAX_LENGTH", "256"))
    # "error" to force using ML model, "rule" to allow fallback
    SENTIMENT_FALLBACK: str = os.getenv("SENTIMENT_FALLBACK", "error")
    # For binary models: if max prob < threshold, return neutral
    SENTIMENT_NEUTRAL_THRESHOLD: float = float(os.getenv("SENTIMENT_NEUTRAL_THRESHOLD", "0.6"))
    # For 3-class models: if top-2 margin is small, map to neutral
    SENTIMENT_NEUTRAL_MARGIN: float = float(os.getenv("SENTIMENT_NEUTRAL_MARGIN", "0.0"))
    SENTIMENT_RULE_OVERRIDE: bool = os.getenv("SENTIMENT_RULE_OVERRIDE", "false").lower() == "true"

    # Alerts (Email/Telegram)
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASS: str = os.getenv("SMTP_PASS", "")
    SMTP_TLS: bool = os.getenv("SMTP_TLS", "true").lower() == "true"
    ALERT_EMAIL_FROM: str = os.getenv("ALERT_EMAIL_FROM", "")
    ALERT_EMAIL_TO: str = os.getenv("ALERT_EMAIL_TO", "")
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    # Tắt tất cả job nền một lần (auto-pilot + page monitor + alert scheduler) — tiện khi chỉ dev API
    REPUTA_BACKGROUND_JOBS: bool = os.getenv("REPUTA_BACKGROUND_JOBS", "true").lower() == "true"
    ALERT_SCHEDULE_ENABLED: bool = os.getenv("ALERT_SCHEDULE_ENABLED", "true").lower() == "true"
    ALERT_SCHEDULE_MINUTES: int = int(os.getenv("ALERT_SCHEDULE_MINUTES", "5"))
    ALERT_SCHEDULE_DAYS: int = int(os.getenv("ALERT_SCHEDULE_DAYS", "7"))
    ALERT_SCHEDULE_MIN_COUNT: int = int(os.getenv("ALERT_SCHEDULE_MIN_COUNT", "20"))
    ALERT_SCHEDULE_SPIKE_RATIO: float = float(os.getenv("ALERT_SCHEDULE_SPIKE_RATIO", "1.5"))
    # Demo: hạ ngưỡng scheduler + gợi ý UI khi không có chủ đề vượt ngưỡng
    ALERT_PREVIEW_MODE: bool = os.getenv("ALERT_PREVIEW_MODE", "false").lower() == "true"
    ALERT_PREVIEW_MIN_COUNT: int = int(os.getenv("ALERT_PREVIEW_MIN_COUNT", "5"))
    # Chủ đề chỉ báo điện tử: khi thiếu BL crawl, cảnh báo nếu đủ tin + tỉ lệ âm/ngưỡng hoặc spike tin
    ALERT_NEWS_ONLY_ARTICLE_FALLBACK_MIN: int = int(os.getenv("ALERT_NEWS_ONLY_ARTICLE_FALLBACK_MIN", "5"))
    # Default bật để demo auto-monitor theo chu kỳ hoạt động ngay sau khi chạy local
    AUTO_PILOT_ENABLED: bool = os.getenv("AUTO_PILOT_ENABLED", "true").lower() == "true"
    AUTO_PILOT_TICK_MINUTES: int = int(os.getenv("AUTO_PILOT_TICK_MINUTES", "1"))
    # Giới hạn thời lượng mỗi chu kỳ auto-pilot để không chiếm lock quá lâu, tránh chặn page monitor.
    AUTO_PILOT_MAX_RUN_SECONDS: int = int(os.getenv("AUTO_PILOT_MAX_RUN_SECONDS", "25"))

    # Page Monitor (Fanpage/Group monitoring)
    PAGE_MONITOR_ENABLED: bool = os.getenv("PAGE_MONITOR_ENABLED", "true").lower() == "true"
    # Tick global: 2 phút giúp bám chu kỳ 2-3 phút nhưng đỡ tải hơn tick=1.
    PAGE_MONITOR_TICK_MINUTES: int = int(os.getenv("PAGE_MONITOR_TICK_MINUTES", "2"))
    # Mỗi trang mới mặc định quét 3 phút/lần (vẫn cho phép user chỉnh 2-30 phút).
    PAGE_MONITOR_DEFAULT_INTERVAL_MINUTES: int = int(os.getenv("PAGE_MONITOR_DEFAULT_INTERVAL_MINUTES", "3"))
    PAGE_MONITOR_DEFAULT_RETENTION_DAYS: int = int(os.getenv("PAGE_MONITOR_DEFAULT_RETENTION_DAYS", "30"))
    PAGE_MONITOR_RATE_LIMIT_SECONDS: int = int(os.getenv("PAGE_MONITOR_RATE_LIMIT_SECONDS", "2"))
    # Nghiệp vụ cốt lõi cho luồng giám sát fanpage/group.
    # - target posts: luôn cố gắng lấy tối thiểu 30 bài mới nhất mỗi lần quét.
    # - target comments: phân tích 50 BL/bài; nếu bài có dưới 50 BL thì lấy toàn bộ.
    PAGE_MONITOR_TARGET_POSTS: int = int(os.getenv("PAGE_MONITOR_TARGET_POSTS", "30"))
    PAGE_MONITOR_INITIAL_TARGET_POSTS: int = int(os.getenv("PAGE_MONITOR_INITIAL_TARGET_POSTS", "5"))
    PAGE_MONITOR_TARGET_COMMENTS: int = int(os.getenv("PAGE_MONITOR_TARGET_COMMENTS", "10"))
    # Giới hạn bài đã lưu theo từng chủ đề giám sát (xóa bài cũ sau crawl/autopilot).
    TOPIC_MAX_STORED_ARTICLES: int = int(os.getenv("TOPIC_MAX_STORED_ARTICLES", "50"))
    # Cửa sổ thống kê trên thẻ chủ đề (GET /monitoring/topics) — đồng bộ với màn chi tiết 7 ngày.
    MONITORING_TOPIC_SNAPSHOT_DAYS: int = int(os.getenv("MONITORING_TOPIC_SNAPSHOT_DAYS", "7"))

    # Giữ tương thích ngược với code cũ.
    PAGE_MONITOR_MIN_COMMENTS: int = int(os.getenv("PAGE_MONITOR_MIN_COMMENTS", "10"))
    PAGE_MONITOR_COMMENT_FETCH_CAP: int = int(os.getenv("PAGE_MONITOR_COMMENT_FETCH_CAP", "800"))
    PAGE_MONITOR_CRAWL_TIMEOUT: int = int(os.getenv("PAGE_MONITOR_CRAWL_TIMEOUT", "150"))
    # Cảnh báo theo tỷ lệ BL tiêu cực: tối thiểu mẫu (mặc định 12 — vẫn có nhánh spike với 8–11 mẫu)
    PAGE_MONITOR_ALERT_MIN_COMMENTS: int = int(os.getenv("PAGE_MONITOR_ALERT_MIN_COMMENTS", "12"))
    # Tránh spam: không lặp cảnh báo cùng video trong cửa sổ giờ (trừ khi xấu thêm đủ ngưỡng leo thang)
    PAGE_MONITOR_ALERT_COOLDOWN_HOURS: float = float(os.getenv("PAGE_MONITOR_ALERT_COOLDOWN_HOURS", "6") or 6)
    PAGE_MONITOR_ALERT_ESCALATE_NEG_RATIO: float = float(os.getenv("PAGE_MONITOR_ALERT_ESCALATE_NEG_RATIO", "0.1") or 0.1)
    # Mỗi lần quét một trang: tối đa bao nhiêu giây (tránh chạy vô hạn / đầy DB)
    PAGE_MONITOR_SCAN_BUDGET_SECONDS: int = int(os.getenv("PAGE_MONITOR_SCAN_BUDGET_SECONDS", "300"))
    # Song song: với SQLite một file, >1 writer dễ OperationalError "database is locked" (NullPool + nhiều job).
    # Mặc định 1 slot ghi + 1 worker quét nguồn khi dùng sqlite; Postgres/SQL Server vẫn 3.
    PAGE_MONITOR_MAX_PARALLEL_WRITES: int = int(
        os.getenv("PAGE_MONITOR_MAX_PARALLEL_WRITES", "1" if _db_url_uses_sqlite() else "3")
    )
    PAGE_MONITOR_PARALLEL_SOURCE_SCANS: int = int(
        os.getenv("PAGE_MONITOR_PARALLEL_SOURCE_SCANS", "1" if _db_url_uses_sqlite() else "3")
    )
    PAGE_MONITOR_INITIAL_SCAN_BUDGET_SECONDS: int = int(os.getenv("PAGE_MONITOR_INITIAL_SCAN_BUDGET_SECONDS", "120"))
    PAGE_MONITOR_FIRST_RUN_LOCK_WAIT_SECONDS: int = int(os.getenv("PAGE_MONITOR_FIRST_RUN_LOCK_WAIT_SECONDS", "90"))
    PAGE_MONITOR_FIRST_RUN_SCAN_SECONDS: int = int(os.getenv("PAGE_MONITOR_FIRST_RUN_SCAN_SECONDS", "120"))
    PAGE_MONITOR_STALE_CYCLE_SECONDS: int = int(os.getenv("PAGE_MONITOR_STALE_CYCLE_SECONDS", "420"))
    PAGE_MONITOR_STALE_SOURCE_SECONDS: int = int(os.getenv("PAGE_MONITOR_STALE_SOURCE_SECONDS", "360"))
    PAGE_MONITOR_MAX_STORED_POSTS: int = int(os.getenv("PAGE_MONITOR_MAX_STORED_POSTS", "50"))
    # Retry nhẹ cho crawl từng post/pipeline, ưu tiên ổn định hơn tốc độ.
    PAGE_MONITOR_SCAN_RETRY_ATTEMPTS: int = int(os.getenv("PAGE_MONITOR_SCAN_RETRY_ATTEMPTS", "2"))
    PAGE_MONITOR_SCAN_RETRY_BASE_SECONDS: float = float(os.getenv("PAGE_MONITOR_SCAN_RETRY_BASE_SECONDS", "1.0"))
    PAGE_MONITOR_PIPELINE_RETRY_ATTEMPTS: int = int(os.getenv("PAGE_MONITOR_PIPELINE_RETRY_ATTEMPTS", "2"))
    PAGE_MONITOR_PIPELINE_RETRY_BASE_SECONDS: float = float(os.getenv("PAGE_MONITOR_PIPELINE_RETRY_BASE_SECONDS", "1.2"))
    PAGE_MONITOR_MIN_MARKDOWN_CHARS: int = int(os.getenv("PAGE_MONITOR_MIN_MARKDOWN_CHARS", "80"))
    PAGE_MONITOR_MIN_RAW_HTML_CHARS: int = int(os.getenv("PAGE_MONITOR_MIN_RAW_HTML_CHARS", "1200"))

    # YouTube Data API v3 (free tier: 10,000 units/day)
    YOUTUBE_API_KEY: str = os.getenv("YOUTUBE_API_KEY", "")
    # Giám sát kênh: mục tiêu BL/video (50–500). Khác PAGE_MONITOR_TARGET_COMMENTS (5–10) dùng cho FB/IG/TikTok.
    YOUTUBE_MONITOR_TARGET_COMMENTS: int = int(os.getenv("YOUTUBE_MONITOR_TARGET_COMMENTS", "100"))
    # Trần mỗi lần gọi get_video_comments (100–500); pagination commentThreads.list tới khi đủ hoặc hết.
    YOUTUBE_COMMENT_MAX_FETCH: int = int(os.getenv("YOUTUBE_COMMENT_MAX_FETCH", "500"))
    # Full coverage mode: quét nhiều trang và tính sentiment trên toàn bộ bình luận (UI chỉ hiển thị sample).
    YOUTUBE_FULL_SCAN_ENABLED: bool = os.getenv("YOUTUBE_FULL_SCAN_ENABLED", "true").lower() == "true"
    YOUTUBE_COMMENT_SCAN_MAX_PAGES: int = int(os.getenv("YOUTUBE_COMMENT_SCAN_MAX_PAGES", "100"))
    YOUTUBE_MAX_COMMENTS_PER_VIDEO: int = int(os.getenv("YOUTUBE_MAX_COMMENTS_PER_VIDEO", "5000"))
    # relevance | time — map YouTube API `order`
    YOUTUBE_COMMENT_ORDER: str = os.getenv("YOUTUBE_COMMENT_ORDER", "relevance")
    # Lấy phản hồi (comments.list theo parentId) — tốn thêm ~1 quota/parent + pagination.
    YOUTUBE_FETCH_REPLIES: bool = os.getenv("YOUTUBE_FETCH_REPLIES", "false").lower() == "true"
    YOUTUBE_REPLY_MAX_PARENTS: int = int(os.getenv("YOUTUBE_REPLY_MAX_PARENTS", "25"))
    YOUTUBE_REPLY_MAX_PER_PARENT: int = int(os.getenv("YOUTUBE_REPLY_MAX_PER_PARENT", "80"))
    YOUTUBE_REPLY_EXTRA_CAP: int = int(os.getenv("YOUTUBE_REPLY_EXTRA_CAP", "150"))
    # Chỉ N bình luận đầu chạy ML sentiment trong luồng fetch (còn lại neutral để tránh timeout).
    YOUTUBE_COMMENT_INLINE_SENTIMENT_LIMIT: int = int(os.getenv("YOUTUBE_COMMENT_INLINE_SENTIMENT_LIMIT", "120"))
    YOUTUBE_COMMENT_INLINE_EMOTION_LIMIT: int = int(os.getenv("YOUTUBE_COMMENT_INLINE_EMOTION_LIMIT", "80"))

    # Post detail: chống spam backfill khi user reload liên tục.
    PAGE_MONITOR_POST_BACKFILL_COOLDOWN_MINUTES: int = int(os.getenv("PAGE_MONITOR_POST_BACKFILL_COOLDOWN_MINUTES", "5"))

    # Kill-switch: tắt hoàn toàn việc gọi commentThreads/comments.list (giảm tải + tránh 403/429).
    YOUTUBE_FETCH_COMMENTS_ENABLED: bool = os.getenv("YOUTUBE_FETCH_COMMENTS_ENABLED", "true").lower() == "true"
    # Circuit breaker khi YouTube trả 401/403: tạm ngừng gọi thêm trong N giây.
    YOUTUBE_FORBIDDEN_CIRCUIT_OPEN_SECONDS: int = int(os.getenv("YOUTUBE_FORBIDDEN_CIRCUIT_OPEN_SECONDS", "1800"))

    # Demo thương mại: seed FB/IG/TikTok với bài + BL mẫu (không thay YouTube/Reddit). Bản demo: mặc định bật.
    REPUTA_SOCIAL_DEMO_MODE: bool = os.getenv("REPUTA_SOCIAL_DEMO_MODE", "true").lower() == "true"
    # Page Monitor (Facebook / Instagram / TikTok): không crawl thật — chỉ dữ liệu minh họa. Đặt false nếu sau này tích hợp Graph/API crawl.
    REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY: bool = os.getenv(
        "REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY", "true"
    ).lower() == "true"
    # Kill-switch: tắt hoàn toàn crawl Facebook trong Page Monitor (bỏ qua mbasic/m/Crawl4AI/playwright).
    REPUTA_PAGE_MONITOR_FACEBOOK_ENABLED: bool = os.getenv(
        "REPUTA_PAGE_MONITOR_FACEBOOK_ENABLED", "false"
    ).lower() == "true"

    # Reddit OAuth2 (application-only) — đọc subreddit / comment public
    REDDIT_CLIENT_ID: str = os.getenv("REDDIT_CLIENT_ID", "")
    REDDIT_CLIENT_SECRET: str = os.getenv("REDDIT_CLIENT_SECRET", "")
    REDDIT_USER_AGENT: str = os.getenv("REDDIT_USER_AGENT", "")

    # Facebook Graph API (optional) — Page Access Token cho **chính Page đó**; ổn định hơn scrape HTML.
    FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN: str = os.getenv("FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN", "")
    FACEBOOK_GRAPH_API_VERSION: str = os.getenv("FACEBOOK_GRAPH_API_VERSION", "v21.0")
    # CSV vanity slug fanpage được phép dùng token (không khớp username Graph vẫn OK), ví dụ: htxnuoilon,myshop
    FACEBOOK_GRAPH_ALLOWED_SLUGS: str = os.getenv("FACEBOOK_GRAPH_ALLOWED_SLUGS", "")
    # true: luôn dùng feed /me của token cho mọi fanpage không phải group (rủi ro nếu monitor nhiều Page không trùng token)
    FACEBOOK_GRAPH_RELAX_SLUG_MATCH: bool = os.getenv("FACEBOOK_GRAPH_RELAX_SLUG_MATCH", "false").lower() == "true"

    # Facebook: Crawl4AI subprocess (Chromium) + Playwright cho facebook.com — mặc định TẮT để demo không tự mở cửa sổ trình duyệt.
    # Bật true chỉ khi chấp nhận chạy Chromium (headless hoặc có thể headed tùy môi trường).
    REPUTA_FACEBOOK_BROWSER_CRAWL: bool = os.getenv("REPUTA_FACEBOOK_BROWSER_CRAWL", "false").lower() == "true"
    # Tùy chọn: bật Playwright chỉ khi REPUTA_FACEBOOK_BROWSER_CRAWL=true (fallback BL trong page monitor).
    FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED: bool = os.getenv("FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED", "false").lower() == "true"

    # Facebook cookie (optional). Luồng Page Monitor hiện tại không phụ thuộc cookie.
    FACEBOOK_COOKIE: str = os.getenv("FACEBOOK_COOKIE", "")
    # Playwright storage state (JSON) — đăng nhập sẵn, tương thích pipeline crawl4ai đã test
    FACEBOOK_STORAGE_STATE: str = os.getenv("FACEBOOK_STORAGE_STATE", "")
    # Khi mbasic trả login_wall nhưng vẫn thử Crawl4AI (đã có cookie/storage hợp lệ), giới hạn timeout để không chiếm worker ~100s+
    PAGE_MONITOR_LOGIN_WALL_C4AI_TIMEOUT: int = int(os.getenv("PAGE_MONITOR_LOGIN_WALL_C4AI_TIMEOUT", "40"))
    # true: không gọi Crawl4AI sau login_wall mbasic (kể cả có cookie); chỉ dùng khi muốn fail-fast tuyệt đối
    FACEBOOK_LOGIN_WALL_FAIL_FAST: bool = os.getenv("FACEBOOK_LOGIN_WALL_FAIL_FAST", "false").lower() == "true"
    FACEBOOK_CRAWL_MAX_SCROLL_STEPS: int = int(os.getenv("FACEBOOK_CRAWL_MAX_SCROLL_STEPS", "90"))
    # True: giống Reputa-Demo1 — Crawl4AI đơn giản (delay 5s, scroll ≤120, không magic/js) — markdown ổn cho parser BL
    FACEBOOK_CRAWL_DEMO1_STYLE: bool = os.getenv("FACEBOOK_CRAWL_DEMO1_STYLE", "true").lower() == "true"
    # Khi DEMO1_STYLE=false: unlimited scroll + JS mở rộng (theo FACEBOOK_UNLIMITED_SCROLL / FACEBOOK_CRAWL_EXPAND_JS)
    FACEBOOK_UNLIMITED_SCROLL: bool = os.getenv("FACEBOOK_UNLIMITED_SCROLL", "true").lower() == "true"
    FACEBOOK_CRAWL_EXPAND_JS: bool = os.getenv("FACEBOOK_CRAWL_EXPAND_JS", "true").lower() == "true"
    # URL Analyzer only: override scroll depth for Facebook (0 = use FACEBOOK_CRAWL_MAX_SCROLL_STEPS)
    URL_ANALYZER_FB_MAX_SCROLL_STEPS: int = int(os.getenv("URL_ANALYZER_FB_MAX_SCROLL_STEPS", "0"))
    URL_ANALYZER_SOCIAL_MAX_SCROLL_STEPS: int = int(os.getenv("URL_ANALYZER_SOCIAL_MAX_SCROLL_STEPS", "72"))
    # IG/TikTok profile: scroll sâu hơn URL Analyzer — tăng cơ hội lazy-load feed video.
    PAGE_MONITOR_SOCIAL_MAX_SCROLL_STEPS: int = int(os.getenv("PAGE_MONITOR_SOCIAL_MAX_SCROLL_STEPS", "96"))
    # Fallback Playwright DOM for comments — chỉ chạy khi REPUTA_FACEBOOK_BROWSER_CRAWL và FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED đều true.
    FACEBOOK_PLAYWRIGHT_FALLBACK_ENABLED: bool = os.getenv("FACEBOOK_PLAYWRIGHT_FALLBACK_ENABLED", "false").lower() == "true"
    FACEBOOK_PLAYWRIGHT_HEADLESS: bool = os.getenv("FACEBOOK_PLAYWRIGHT_HEADLESS", "true").lower() == "true"

    # Daily digest: cache AI output to avoid Gemini on every GET
    DIGEST_AI_CACHE_SECONDS: int = int(os.getenv("DIGEST_AI_CACHE_SECONDS", "3600"))
    # Gemini circuit breaker after repeated 429 (any endpoint using shared client)
    GEMINI_CIRCUIT_FAILURE_THRESHOLD: int = int(os.getenv("GEMINI_CIRCUIT_FAILURE_THRESHOLD", "4"))
    GEMINI_CIRCUIT_OPEN_SECONDS: int = int(os.getenv("GEMINI_CIRCUIT_OPEN_SECONDS", "900"))
    GEMINI_MAX_GENERATE_RETRIES: int = int(os.getenv("GEMINI_MAX_GENERATE_RETRIES", "4"))
    # true = sleep/retry lâu khi 429 (chỉ cho job nền); false = fail nhanh, không block thread HTTP/UX
    GEMINI_QUOTA_BACKOFF_SLEEP: bool = os.getenv("GEMINI_QUOTA_BACKOFF_SLEEP", "false").lower() == "true"

    # Crawl4AI (external venv)
    CRAWL4AI_PYTHON: str = os.getenv(
        "CRAWL4AI_PYTHON",
        str(DEFAULT_CRAWL4AI_PYTHON) if DEFAULT_CRAWL4AI_PYTHON.exists() else "",
    )
    # Facebook: "simple" = AsyncWebCrawler tối giản; "enhanced" = BrowserConfig + scroll (mặc định, giống Reputa-Demo1)
    CRAWL4AI_FACEBOOK_MODE: str = os.getenv("CRAWL4AI_FACEBOOK_MODE", "enhanced")

    # Comment APIs (optional templates with {article_id}, {limit}, {offset})
    TUOITRE_COMMENT_API: str = os.getenv(
        "TUOITRE_COMMENT_API",
        "https://tuoitre.vn/api/comment?object_id={article_id}&limit={limit}&offset={offset}"
    )
    TUOITRE_COMMENT_APP_KEY: str = os.getenv(
        "TUOITRE_COMMENT_APP_KEY",
        "lHLShlUMAshjvNkHmBzNqERFZammKUXB1DjEuXKfWAwkunzW6fFbfrhP/IG0Xwp7aPwhwIuucLW1TVC9lzmUoA=="
    )
    VNEXPRESS_COMMENT_API: str = os.getenv(
        "VNEXPRESS_COMMENT_API",
        "https://usi-saas.vnexpress.net/index/get?objectid={article_id}&site=1&limit={limit}&offset={offset}"
    )
    COMMENT_SENSITIVE_KEYWORDS: str = os.getenv(
        "COMMENT_SENSITIVE_KEYWORDS",
        "tố cáo,bất cập,bức xúc,khiếu nại,lừa đảo,tham nhũng,vi phạm,tai nạn"
    )
    
    # --- Topic relevance (precision-first news matching) ---
    TOPIC_RELEVANCE_GATE_ENABLED: bool = os.getenv("TOPIC_RELEVANCE_GATE_ENABLED", "true").lower() == "true"
    TOPIC_RELEVANCE_MIN_COMBINED: float = float(os.getenv("TOPIC_RELEVANCE_MIN_COMBINED", "0.34"))
    TOPIC_RELEVANCE_WEIGHT_KEYWORD: float = float(os.getenv("TOPIC_RELEVANCE_WEIGHT_KEYWORD", "0.58"))
    TOPIC_RELEVANCE_EMBED_ENABLED: bool = os.getenv("TOPIC_RELEVANCE_EMBED_ENABLED", "false").lower() == "true"
    TOPIC_RELEVANCE_EMBED_MODEL: str = os.getenv(
        "TOPIC_RELEVANCE_EMBED_MODEL",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    )
    TOPIC_RELEVANCE_EMBED_THRESHOLD: float = float(os.getenv("TOPIC_RELEVANCE_EMBED_THRESHOLD", "0.38"))
    # Insight / trend chỉ “chắc” khi đủ mẫu + đa nguồn (điều chỉnh trước demo).
    TREND_INSIGHT_MIN_ARTICLES: int = int(os.getenv("TREND_INSIGHT_MIN_ARTICLES", "5"))
    TREND_INSIGHT_MIN_RELEVANCE: float = float(os.getenv("TREND_INSIGHT_MIN_RELEVANCE", "0.42"))
    TREND_INSIGHT_MIN_DISTINCT_SOURCES: int = int(os.getenv("TREND_INSIGHT_MIN_DISTINCT_SOURCES", "2"))
    TREND_INSIGHT_COUNT_LEGACY_WITHOUT_SCORE: bool = os.getenv(
        "TREND_INSIGHT_COUNT_LEGACY_WITHOUT_SCORE", "true"
    ).lower() == "true"
    TOPIC_MAX_ARTICLES_PER_SOURCE_PER_DAY: int = int(os.getenv("TOPIC_MAX_ARTICLES_PER_SOURCE_PER_DAY", "8"))

    # App Info
    APP_NAME: str = "Hệ thống giám sát dư luận & cảnh báo truyền thông"
    APP_VERSION: str = "1.0.0"
    APP_DESCRIPTION: str = "Thu thập, phân tích cảm xúc và cảnh báo rủi ro truyền thông từ báo chí điện tử."
    
    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
