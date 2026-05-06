"""
Pydantic schemas for Reputa Demo
"""
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, validator
from typing import Optional, List, Any
from datetime import datetime


# ========== User Schemas ==========

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: Optional[str] = None
    phone: Optional[str] = None
    organization: Optional[str] = None
    department: Optional[str] = None
    
    @field_validator('password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("Mật khẩu phải có ít nhất 6 ký tự")
        # Warn if password is very long (will be truncated to 72 bytes)
        password_bytes = v.encode('utf-8')
        if len(password_bytes) > 72:
            # Password will be truncated, but we allow it
            # The truncation happens in get_password_hash
            pass
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: Optional[str] = None
    phone: Optional[str] = None
    organization: Optional[str] = None
    department: Optional[str] = None
    is_active: bool
    is_admin: bool
    created_at: Optional[str] = None  # Serialize as string for JSON compatibility
    
    class Config:
        from_attributes = True


# ========== Topic Schemas ==========

class TopicCreate(BaseModel):
    name: str
    main_keyword: str
    related_keywords: Optional[List[str]] = None
    exclude_keywords: Optional[List[str]] = None
    category: Optional[str] = None
    description: Optional[str] = None
    negative_threshold: Optional[float] = None
    intent_keywords: Optional[List[str]] = None
    monitor_platforms: Optional[List[str]] = None
    auto_monitor_enabled: Optional[bool] = False
    auto_monitor_interval_minutes: Optional[int] = 15


class TopicUpdate(BaseModel):
    name: Optional[str] = None
    main_keyword: Optional[str] = None
    related_keywords: Optional[List[str]] = None
    exclude_keywords: Optional[List[str]] = None
    category: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    negative_threshold: Optional[float] = None
    intent_keywords: Optional[List[str]] = None
    monitor_platforms: Optional[List[str]] = None
    auto_monitor_enabled: Optional[bool] = None
    auto_monitor_interval_minutes: Optional[int] = None


class TopicOut(BaseModel):
    id: int
    user_id: int
    name: str
    main_keyword: str
    related_keywords: Optional[List[str]] = None
    exclude_keywords: Optional[List[str]] = None
    category: Optional[str] = None
    description: Optional[str] = None
    is_active: bool
    negative_threshold: Optional[float] = None
    intent_keywords: Optional[List[str]] = None
    monitor_platforms: Optional[List[str]] = None
    auto_monitor_enabled: Optional[bool] = False
    auto_monitor_interval_minutes: Optional[int] = 15
    last_auto_crawled_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    news_count: Optional[int] = 0
    # official_news = chỉ báo điện tử: UI/brief không kết luận “tone” báo chủ trương
    narrative_profile: Optional[str] = None

    class Config:
        from_attributes = True


class TopicMatchOut(BaseModel):
    id: int
    name: str
    main_keyword: str
    matched_keywords: List[str] = []


# ========== News Article Schemas ==========

class NewsArticleOut(BaseModel):
    id: int
    topic_id: int
    title: str
    content: Optional[str] = None
    summary: Optional[str] = None
    source: str
    source_url: str
    author: Optional[str] = None
    published_date: Optional[datetime] = None
    sentiment: str
    sentiment_score: Optional[float] = None
    is_spam: bool
    is_saved: bool
    view_count: int
    relevance_score: Optional[float] = None
    relevance_meta: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class NewsArticleUpdate(BaseModel):
    sentiment: Optional[str] = None  # positive, neutral, negative
    is_spam: Optional[bool] = None
    is_saved: Optional[bool] = None


class NewsArticleCreate(BaseModel):
    title: str
    content: Optional[str] = None
    summary: Optional[str] = None
    source: str = "user_input"
    source_url: Optional[str] = None
    author: Optional[str] = None
    published_date: Optional[datetime] = None
    sentiment: Optional[str] = None
    sentiment_score: Optional[float] = None


class ProductAnalyzeRequest(BaseModel):
    title: str
    content: Optional[str] = None
    source_url: Optional[str] = None
    source: str = "product_manual"
    author: Optional[str] = None
    published_date: Optional[datetime] = None
    topic_id: Optional[int] = None


class BulkAnalyzeRequest(BaseModel):
    items: List[ProductAnalyzeRequest]


class AnalyzeResult(BaseModel):
    sentiment: str
    sentiment_score: float
    saved: bool = False
    article: Optional[NewsArticleOut] = None


class CrawlEcomRequest(BaseModel):
    keyword: str
    source: str = "shopee"  # shopee, tiki, lazada (mock)
    limit: int = 5
    topic_id: Optional[int] = None


class CrawlUrlRequest(BaseModel):
    url: str
    selector: Optional[str] = None
    limit: int = 10
    source: Optional[str] = None
    topic_id: Optional[int] = None


class Crawl4aiUrlRequest(BaseModel):
    url: str
    source: Optional[str] = None
    topic_id: Optional[int] = None
    max_chars: Optional[int] = 4000
    extract_reviews: Optional[bool] = False


class CrawlReviewRequest(BaseModel):
    url: str
    source: Optional[str] = None
    topic_id: Optional[int] = None
    limit: int = 10


class CrawlReviewOut(BaseModel):
    title: Optional[str] = None
    username: str
    comment: str
    rating_star: Optional[int] = None
    source: Optional[str] = None
    source_url: Optional[str] = None
    sentiment: str
    sentiment_score: float
    saved: Optional[bool] = False


class SocialPostIn(BaseModel):
    text: str
    source: Optional[str] = None
    source_url: Optional[str] = None
    author: Optional[str] = None
    published_date: Optional[datetime] = None


class SocialIngestRequest(BaseModel):
    posts: List[SocialPostIn]
    topic_id: Optional[int] = None


class CrawlResultOut(BaseModel):
    title: str
    content: str
    source: str
    source_url: Optional[str] = None
    sentiment: str
    sentiment_score: float
    saved: bool = False


class CrawlRunRequest(BaseModel):
    urls: List[str]
    source: Optional[str] = None
    topic_id: Optional[int] = None
    max_chars: Optional[int] = 4000
    crawl_comments: Optional[bool] = False
    comment_limit: Optional[int] = 120


class CrawlRunArticleOut(BaseModel):
    title: str
    content: Optional[str] = None
    source: str
    source_url: Optional[str] = None
    sentiment: str
    sentiment_score: float
    topic_id: Optional[int] = None
    topic_name: Optional[str] = None
    matched_keywords: List[str] = []
    topic_keywords: List[str] = []
    keywords: List[str] = []
    highlights: List[str] = []
    negative_sentences: List[str] = []
    published_date: Optional[datetime] = None
    saved: bool = False


class CommentOut(BaseModel):
    news_article_id: int
    source: str
    article_url: str
    comment_text: str
    username: Optional[str] = None
    like_count: int
    reply_count: int
    created_at: Optional[datetime] = None
    sentiment: str
    sentiment_score: float
    emotion_label: Optional[str] = None


class CommentSummaryOut(BaseModel):
    total_comments: int
    sentiment_counts: dict[str, int]
    negative_top: List[CommentOut]
    items: List[CommentOut] = []
    negative_ratio: float = 0.0
    sensitive_hits: int = 0
    alert_level: str = "safe"


class NewsArticleDetailOut(BaseModel):
    article: NewsArticleOut
    topic_name: Optional[str] = None
    comments: List[CommentOut] = []
    featured_comments: List[CommentOut] = []
    sentiment_summary: dict[str, Any] = {}
    ai_brief: Optional[dict[str, Any]] = None
    media_risk: Optional[dict[str, Any]] = None
    key_points: List[str] = []
    implication: Optional[str] = None
    recommended_actions: List[str] = []
    related_articles: List[dict[str, Any]] = []
    # Gói phân tích có cấu trúc (LLM + fallback); UI tách bạch với dữ liệu crawl
    insight_pack: Optional[dict[str, Any]] = None
    # Luồng đoạn/ảnh/video (giống phân tích URL) khi tải lại HTML từ link bài
    article_flow: List[dict[str, Any]] = Field(default_factory=list)


class CrawlRunResponseOut(BaseModel):
    task_id: Optional[str] = None
    status: str = "success"
    articles: List[CrawlRunArticleOut] = []
    comments: Optional[CommentSummaryOut] = None


class MonitoringSetupRequest(BaseModel):
    topic_name: str
    topic_query: str
    platforms: List[str]
    news_sources: Optional[List[str]] = None
    include_foreign_news: bool = False
    auto_monitor_enabled: bool = True
    auto_monitor_interval_minutes: int = 15
    crawl_comments: bool = True
    comment_limit: int = 30
    max_urls: int = 8

    @field_validator("topic_name", "topic_query")
    @classmethod
    def validate_required_text(cls, v: str) -> str:
        value = (v or "").strip()
        if len(value) < 2:
            raise ValueError("Tên chủ đề và nội dung chủ đề phải có ít nhất 2 ký tự")
        return value

    @field_validator("platforms")
    @classmethod
    def validate_platforms(cls, v: List[str]) -> List[str]:
        normalized = []
        seen = set()
        for item in v or []:
            p = (item or "").strip().lower()
            if not p or p in seen:
                continue
            seen.add(p)
            normalized.append(p)
        if not normalized:
            raise ValueError("Vui lòng chọn ít nhất 1 nền tảng")
        return normalized

    @field_validator("news_sources")
    @classmethod
    def normalize_news_sources(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if not v:
            return []
        out: list[str] = []
        seen = set()
        for item in v:
            host = (item or "").strip().lower().replace("www.", "")
            if host and host not in seen:
                seen.add(host)
                out.append(host)
        return out

    @field_validator("auto_monitor_interval_minutes")
    @classmethod
    def validate_interval(cls, v: int) -> int:
        if v < 1 or v > 30:
            raise ValueError("Chu kỳ quét tự động phải trong khoảng 1-30 phút")
        return v

    @field_validator("comment_limit")
    @classmethod
    def validate_comment_limit(cls, v: int) -> int:
        if v < 10 or v > 120:
            raise ValueError("Số bình luận phải trong khoảng 10-120")
        return v

    @field_validator("max_urls")
    @classmethod
    def validate_max_urls(cls, v: int) -> int:
        if v < 4 or v > 30:
            raise ValueError("Số bài crawl phải trong khoảng 4-30")
        return v


class MonitoringSetupOut(BaseModel):
    topic_id: int
    topic_name: str
    extracted_keywords: List[str]
    generated_urls: List[str]
    source_results: List[dict[str, Any]] = []
    google_news_results: List[dict[str, Any]] = []
    articles_count: int
    comments_count: int
    community_trend: dict[str, Any]
    suggestions: List[str]


class MonitoringTopicOut(BaseModel):
    topic_id: int
    topic_name: str
    platforms: List[str]
    intent_keywords: List[str]
    interval_minutes: int
    auto_monitor_enabled: bool = True
    last_auto_crawled_at: Optional[datetime] = None
    recent_articles_7d: int = Field(description="Số bài trong cửa sổ snapshot (mặc định 7 ngày)")
    recent_comments_7d: int = Field(description="Số comment trong cửa sổ snapshot (mặc định 7 ngày)")
    negative_ratio_7d: float = Field(description="% tiêu cực (bài+BL) trong cùng cửa sổ snapshot")
    status: str
    trend_insight_ready: bool = False
    trend_insight_message: str = ""
    trend_qualified_articles: int = 0
    trend_distinct_sources: int = 0
    trend_min_articles_config: int = 5
    trend_min_sources_config: int = 2


class MonitoringArticleOut(BaseModel):
    article_id: int
    title: str
    source: str
    source_url: str
    sentiment: str
    sentiment_score: Optional[float] = None
    published_at: Optional[datetime] = None
    summary: Optional[str] = None
    content_preview: Optional[str] = None
    comments_count: int = 0
    relevance_score: Optional[float] = None


class MonitoringCommentOut(BaseModel):
    comment_id: int
    article_id: int
    source: str
    username: Optional[str] = None
    comment_text: str
    sentiment: str
    sentiment_score: Optional[float] = None
    created_at: Optional[datetime] = None
    article_title: Optional[str] = None
    article_url: Optional[str] = None


class MonitoringTopicDetailOut(BaseModel):
    topic_id: int
    topic_name: str
    window_days: int
    overview: dict[str, Any]
    articles: List[MonitoringArticleOut]
    comments: List[MonitoringCommentOut]


class CrawlRunDebugOut(BaseModel):
    run_id: int
    trigger_type: str
    status: str
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    total_candidates: int = 0
    selected_urls_count: int = 0
    crawled_success_count: int = 0
    crawled_failed_count: int = 0
    comments_count: int = 0
    fallback_saved_count: int = 0
    selected_urls: List[str] = []
    failed_urls: List[str] = []
    error_message: Optional[str] = None


class ArticleQueryOut(BaseModel):
    id: int
    topic_id: int
    topic_name: Optional[str] = None
    title: str
    summary: Optional[str] = None
    source: str
    source_url: str
    published_date: Optional[datetime] = None
    sentiment: str
    sentiment_score: Optional[float] = None
    created_at: datetime


class AlertOut(BaseModel):
    alert_record_id: Optional[int] = None  # chỉ có với alert lưu DB (vd. alerts_v2)
    alert_type: str
    source_type: str = "topic"  # topic | page_monitor
    source_id: Optional[int] = None
    source_name: str
    topic_id: Optional[int] = None
    topic_name: Optional[str] = None
    page_id: Optional[int] = None
    page_name: Optional[str] = None
    severity: str
    negative_ratio: float
    negative_count: int
    total_count: int
    window_days: int
    created_at: datetime
    # Cảnh báo nóng — kèm luồng giám sát (video/kênh)
    summary_line: str = ""
    post_id: Optional[int] = None
    artifact_url: Optional[str] = None
    heat_source_subtype: Optional[str] = None
    # Một dòng chẩn đoán từ cache insight (không có nếu chưa từng tạo)
    diagnostic_preview: Optional[str] = None


class AdvisoryPlanOut(BaseModel):
    """Kịch bản AI Alerts — luôn là JSON có cấu trúc, không Markdown thô."""

    situation_summary: str
    likely_drivers: List[str] = Field(default_factory=list)
    recommended_actions: List[str] = Field(default_factory=list)
    press_or_public_statement: Optional[str] = None
    risk_disclaimer: str = ""
    severity_hint: str = "medium"


class AlertAdviseResponse(BaseModel):
    advisory: AdvisoryPlanOut
    source: str  # gemini | mock


class AlertDismissIn(BaseModel):
    """Ẩn một thẻ cảnh báo: chủ đề (-dismissal có hạn) hoặc page monitor (đánh dấu đã xử lý)."""

    source_type: str  # topic | page_monitor
    topic_id: Optional[int] = None
    heat_source_subtype: Optional[str] = None
    alert_type: Optional[str] = None
    alert_record_id: Optional[int] = None
    window_days: int = Field(7, ge=1, le=365)


class AlertDismissOut(BaseModel):
    ok: bool = True
    mode: str  # dismissed_topic | resolved_page_monitor


class HeatInsightTheme(BaseModel):
    theme: str
    approx_freq_label: str = ""
    snippets: List[str] = Field(default_factory=list)


class HeatAlertInsightOut(BaseModel):
    """Gói hiển thị phân tích cảnh báo nóng (có cache)."""
    status: str  # ok | insufficient_data | error
    generation_state: str  # fresh_cache | stale_cache | live | heuristic_live
    cached: bool = False
    stale: bool = False
    confidence: str = "low"  # low | medium | high
    sample_note: str = ""
    main_hypothesis: str = ""
    evidence_themes: List[HeatInsightTheme] = Field(default_factory=list)
    positives: List[HeatInsightTheme] = Field(default_factory=list)
    positives_gap_reason: Optional[str] = None
    next_steps: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "Phân tích do AI hỗ trợ quan sát; không thay thế quyết định của bạn — vui lòng đối chiếu nội dung thật."
    )
    updated_at: Optional[datetime] = None
    error_detail: Optional[str] = None


class DashboardSummaryOut(BaseModel):
    total_topics: int
    total_articles: int
    positive_count: int
    neutral_count: int
    negative_count: int
    positive_percentage: float
    neutral_percentage: float
    negative_percentage: float
    period_days: int
    top_topics: List[dict[str, Any]]
    articles_by_day: List[dict[str, Any]]
    emotion_distribution: Optional[dict[str, int]] = None
    risk_score: Optional[float] = 0.0
    risk_level: Optional[str] = "LOW"
    alerts: Optional[List[dict[str, Any]]] = []
    trending_keywords: Optional[List[dict[str, Any]]] = []
    sentiment_timeline: Optional[List[dict[str, Any]]] = []
    monitored_overview: Optional[dict[str, Any]] = None
    brand_health_score: Optional[int] = 0
    executive_summary: Optional[dict[str, Any]] = None
    opportunities: Optional[List[str]] = []
    anomalies: Optional[List[str]] = []
    overview_kpis: Optional[List[dict[str, Any]]] = []
    risk_radar: Optional[List[dict[str, Any]]] = []
    trend_timeseries: Optional[List[dict[str, Any]]] = []
    channel_breakdown: Optional[List[dict[str, Any]]] = []
    ai_brief: Optional[dict[str, Any]] = None
    actions: Optional[List[dict[str, Any]]] = []
    what_changed: Optional[List[str]] = []
    data_coverage: Optional[dict[str, Any]] = None


class CrawlRssRequest(BaseModel):
    feed_url: str
    limit: int = 20
    source: Optional[str] = None
    topic_id: Optional[int] = None


# ========== Page Monitor Schemas ==========

class MonitoredPageCreate(BaseModel):
    url: str
    page_type: Optional[str] = "auto"
    monitor_interval_minutes: Optional[int] = 3
    retention_days: Optional[int] = 30

    @field_validator("monitor_interval_minutes")
    @classmethod
    def validate_monitor_interval_create(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if v < 2 or v > 30:
            raise ValueError("monitor_interval_minutes phải nằm trong khoảng 2-30 phút")
        return v

class MonitoredPageUpdate(BaseModel):
    name: Optional[str] = None
    monitor_interval_minutes: Optional[int] = None
    max_posts_per_scan: Optional[int] = None
    retention_days: Optional[int] = None
    auto_repair_enabled: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("monitor_interval_minutes")
    @classmethod
    def validate_monitor_interval_update(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if v < 2 or v > 30:
            raise ValueError("monitor_interval_minutes phải nằm trong khoảng 2-30 phút")
        return v

class MonitoredPageOut(BaseModel):
    id: int
    user_id: int
    name: str
    url: str
    normalized_url: str
    page_type: str
    avatar_url: Optional[str] = None
    description: Optional[str] = None
    monitor_interval_minutes: int
    max_posts_per_scan: int
    retention_days: int
    auto_repair_enabled: bool = True
    last_scanned_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    scan_status: Optional[str] = None
    scan_message: Optional[str] = None
    scan_found_count: Optional[int] = 0
    scan_started_at: Optional[datetime] = None
    scan_finished_at: Optional[datetime] = None
    crawl_duration_seconds: Optional[float] = None
    latest_posts_count: Optional[int] = 0
    last_error_code: Optional[str] = None
    health_status: Optional[str] = None
    total_posts: int
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    positive_count: Optional[int] = 0
    negative_count: Optional[int] = 0
    neutral_count: Optional[int] = 0
    risk_score: Optional[float] = 0.0
    risk_level: Optional[str] = "LOW"
    is_demo_data: bool = False
    comments_count_24h: Optional[int] = 0
    negative_comments_24h: Optional[int] = 0
    negative_ratio_24h: Optional[float] = None

    class Config:
        from_attributes = True

class MediaItemOut(BaseModel):
    """Ảnh/video/thumbnail gắn với một bài monitor — không nhét avatar UI hay tracking pixel."""
    model_config = ConfigDict(extra="ignore")

    type: str = "image"  # image | video | thumbnail | permalink
    url: str
    width: Optional[int] = None
    height: Optional[int] = None
    order: int = 0
    low_confidence: bool = False


class MonitoredPostOut(BaseModel):
    id: int
    page_id: int
    platform: Optional[str] = None
    post_url: str
    fb_post_id: Optional[str] = None
    content_text: Optional[str] = None
    image_urls: Optional[List[str]] = None
    media_items: List[MediaItemOut] = Field(default_factory=list)
    author_name: Optional[str] = None
    posted_at: Optional[datetime] = None
    like_count: Optional[int] = None
    share_count: Optional[int] = None
    view_count: Optional[int] = None
    sentiment: str
    sentiment_score: Optional[float] = None
    emotion_label: Optional[str] = None
    total_comments: int
    positive_count: int
    negative_count: int
    neutral_count: int
    risk_score: Optional[float] = 0.0
    risk_level: Optional[str] = "LOW"
    ai_summary: Optional[str] = None
    last_comment_scan_at: Optional[datetime] = None
    data_quality_status: Optional[str] = "unknown"  # ok | missing_content | missing_comments | repaired
    is_alerted: bool
    created_at: datetime

    @validator("image_urls", pre=True, always=True)
    def parse_image_urls(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            import json
            try:
                return json.loads(v)
            except (json.JSONDecodeError, TypeError):
                return []
        return []

    class Config:
        from_attributes = True

class PageCommentOut(BaseModel):
    id: int
    post_id: int
    comment_text: str
    username: Optional[str] = None
    like_count: int
    reply_count: int
    sentiment: str
    sentiment_score: Optional[float] = None
    emotion_label: Optional[str] = None
    created_at: Optional[datetime] = None
    is_display_sample: bool = False

    class Config:
        from_attributes = True

class PostDetailOut(BaseModel):
    post: MonitoredPostOut
    comments: List[PageCommentOut] = []
    featured_comments: List[PageCommentOut] = []
    sentiment_summary: Optional[dict[str, Any]] = None
    action_recommendation: Optional[str] = None
    # Đánh giá xu hướng + gợi ý theo nội dung bài (backend tự sinh)
    trend_insight: Optional[dict[str, Any]] = None
    # Giới hạn thu thập BL mỗi lần quét (để UI giải thích vs số BL trên Facebook)
    monitor_comment_cap: int = 50
    # YouTube: thống kê API, mục tiêu quét, thứ tự, gợi ý cho chủ kênh
    youtube_comment_context: Optional[dict[str, Any]] = None
    aggregate_sentiment: Optional[dict[str, Any]] = None
    display_comments: List[PageCommentOut] = []
    coverage_info: Optional[dict[str, Any]] = None
    sync_notice: Optional[str] = None
    sync_status: Optional[str] = None

class PageStatsOut(BaseModel):
    page_id: int
    total_posts: int
    total_comments: int
    positive_posts: int
    negative_posts: int
    neutral_posts: int
    positive_comments: int
    negative_comments: int
    neutral_comments: int
    risk_score: float
    risk_level: str
    sentiment_by_day: List[dict[str, Any]] = []
    posts_by_day: List[dict[str, Any]] = []


# ========== Statistics Schemas ==========

class StatisticsOut(BaseModel):
    total_articles: int
    positive_count: int
    neutral_count: int
    negative_count: int
    positive_percentage: float
    neutral_percentage: float
    negative_percentage: float
    articles_by_source: dict[str, int]
    articles_by_day: List[dict[str, Any]]
    top_sources: List[dict[str, Any]]


class DashboardOut(BaseModel):
    total_topics: int
    total_articles: int
    positive_count: int
    neutral_count: int
    negative_count: int
    top_topics: List[dict[str, Any]]
    period_days: int
    articles_by_day: List[dict[str, Any]] = []


# ========== Analysis History Schemas ==========

class AnalysisRequest(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    input_text: Optional[str] = None


class AnalysisHistoryOut(BaseModel):
    id: int
    user_id: int
    title: Optional[str] = None
    content: Optional[str] = None
    input_text: str
    sentiment: str
    sentiment_score: Optional[float] = None
    emotion_label: Optional[str] = None
    created_at: datetime
    
    class Config:
        from_attributes = True
class AnalysisResultOut(BaseModel):
    sentiment: str
    sentiment_score: float
    history: Optional[AnalysisHistoryOut] = None


class AnalysisDashboardOut(BaseModel):
    total: int
    positive_count: int
    neutral_count: int
    negative_count: int
    positive_percentage: float
    neutral_percentage: float
    negative_percentage: float
    recent_days: int
    items_by_day: List[dict[str, Any]] = []
    sentiment_by_day: List[dict[str, Any]] = []