"""
Database models for Reputa Demo
"""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Float, Boolean, Unicode, UnicodeText, Index
from sqlalchemy import UniqueConstraint
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
import os

from backend.database import Base

# Helper to determine if we should use Unicode types (for SQL Server)
_use_unicode = os.environ.get("USE_SQL_SERVER", "false").lower() in ("true", "1", "yes")


class User(Base):
    """User model"""
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    phone = Column(String(20), nullable=True)
    organization = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    department = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    is_active = Column(Boolean(), default=True)
    is_admin = Column(Boolean(), default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    topics = relationship("Topic", back_populates="user", cascade="all, delete-orphan")
    analysis_history = relationship("AnalysisHistory", back_populates="user", cascade="all, delete-orphan")


class Topic(Base):
    """Chủ đề quan tâm - theo dõi từ khóa"""
    __tablename__ = "topics"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    
    # Thông tin chủ đề
    name = Column(Unicode(255) if _use_unicode else String(255), nullable=False)
    main_keyword = Column(Unicode(255) if _use_unicode else String(255), nullable=False, index=True)
    related_keywords = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array
    exclude_keywords = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array
    category = Column(String(50), nullable=True, index=True)  # An ninh quốc phòng, Kinh tế, Xã hội, ...
    description = Column(UnicodeText if _use_unicode else Text, nullable=True)
    negative_threshold = Column(Float, default=0.3)  # Tỷ lệ tiêu cực để cảnh báo
    intent_keywords = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array
    monitor_platforms = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array
    auto_monitor_enabled = Column(Boolean(), default=False, index=True)
    auto_monitor_interval_minutes = Column(Integer, default=15)  # 5-30 phút
    last_auto_crawled_at = Column(DateTime(timezone=True), nullable=True)
    
    # Trạng thái
    is_active = Column(Boolean(), default=True, index=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="topics")
    news_articles = relationship("NewsArticle", back_populates="topic", cascade="all, delete-orphan")
    crawl_runs = relationship("CrawlRun", back_populates="topic", cascade="all, delete-orphan")


class NewsArticle(Base):
    """Tin bài thu thập được"""
    __tablename__ = "news_articles"
    
    id = Column(Integer, primary_key=True, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False, index=True)
    
    # Nội dung
    title = Column(UnicodeText if _use_unicode else Text, nullable=False)
    content = Column(UnicodeText if _use_unicode else Text, nullable=True)
    summary = Column(UnicodeText if _use_unicode else Text, nullable=True)
    
    # Nguồn
    source = Column(String(100), nullable=False, index=True)  # vnexpress, dantri, facebook, zalo, ...
    source_url = Column(String(500), nullable=False, unique=True, index=True)
    author = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    published_date = Column(DateTime(timezone=True), nullable=True, index=True)
    
    # Phân tích
    sentiment = Column(String(20), nullable=False, default="neutral", index=True)  # positive, neutral, negative
    sentiment_score = Column(Float, nullable=True)  # 0.0 - 1.0
    emotion_label = Column(String(50), nullable=True) # anger, fear, sadness, joy, surprise, neutral
    content_hash = Column(String(64), nullable=True, index=True)
    
    # Quản lý
    is_spam = Column(Boolean(), default=False, index=True)
    is_saved = Column(Boolean(), default=False, index=True)
    view_count = Column(Integer, default=0)
    # Điểm khớp chủ đề (0–1) + meta debug JSON — lọc nhầm từ khóa (vd. vàng vs lớp 10).
    relevance_score = Column(Float, nullable=True, index=True)
    relevance_meta = Column(UnicodeText if _use_unicode else Text, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    topic = relationship("Topic", back_populates="news_articles")
    comments = relationship("Comment", back_populates="article", cascade="all, delete-orphan")


class AnalysisHistory(Base):
    """Lịch sử phân tích cảm xúc"""
    __tablename__ = "analysis_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    title = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    content = Column(UnicodeText if _use_unicode else Text, nullable=True)
    input_text = Column(UnicodeText if _use_unicode else Text, nullable=False)

    sentiment = Column(String(20), nullable=False, default="neutral", index=True)
    sentiment_score = Column(Float, nullable=True)
    emotion_label = Column(String(50), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    user = relationship("User", back_populates="analysis_history")


class UrlAnalysisHistory(Base):
    """Lịch sử phân tích URL/link."""
    __tablename__ = "url_analysis_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    url = Column(String(1000), nullable=False, index=True)
    canonical_url = Column(String(1000), nullable=True, index=True)
    title = Column(UnicodeText if _use_unicode else Text, nullable=True)
    content_preview = Column(UnicodeText if _use_unicode else Text, nullable=True)
    platform = Column(String(50), nullable=True, index=True)
    source_name = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    crawl_status = Column(String(30), nullable=True, index=True)
    data_quality = Column(String(50), nullable=True, index=True)
    sentiment = Column(String(20), nullable=True, index=True)
    sentiment_score = Column(Float, nullable=True)
    emotion_label = Column(String(50), nullable=True)
    risk_level = Column(String(20), nullable=True, index=True)
    risk_score = Column(Float, nullable=True)
    summary = Column(UnicodeText if _use_unicode else Text, nullable=True)
    metrics_json = Column(UnicodeText if _use_unicode else Text, nullable=True)
    ai_analysis_json = Column(UnicodeText if _use_unicode else Text, nullable=True)
    response_json = Column(UnicodeText if _use_unicode else Text, nullable=True)
    analyzed_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User")


class Comment(Base):
    """Bình luận người dùng từ báo điện tử"""
    __tablename__ = "comments"

    id = Column(Integer, primary_key=True, index=True)
    news_article_id = Column(Integer, ForeignKey("news_articles.id"), nullable=False, index=True)
    source = Column(String(50), nullable=False, index=True)  # tuoitre / vnexpress
    article_url = Column(String(500), nullable=False, index=True)
    comment_text = Column(UnicodeText if _use_unicode else Text, nullable=False)
    username = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    like_count = Column(Integer, default=0)
    reply_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    sentiment = Column(String(20), nullable=False, default="neutral", index=True)
    sentiment_score = Column(Float, nullable=True)
    emotion_label = Column(String(50), nullable=True)
    comment_hash = Column(String(64), nullable=False, index=True)

    article = relationship("NewsArticle", back_populates="comments")


class Alert(Base):
    """Cảnh báo rủi ro dư luận"""
    __tablename__ = "alerts_v2"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=True)
    alert_type = Column(String(50)) # negative_spike, abnormal_growth, high_risk
    severity = Column(String(20)) # LOW, MEDIUM, HIGH, CRITICAL
    message = Column(Text)
    negative_ratio = Column(Float, nullable=True)
    risk_score = Column(Float, nullable=True)
    is_resolved = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    topic = relationship("Topic")


class UserAlertDismissal(Base):
    """Ẩn tạm cảnh báo chủ đề (tổng hợp) khỏi danh sách /active — hết hạn thì hiện lại nếu vẫn vượt ngưỡng."""

    __tablename__ = "user_alert_dismissals"
    __table_args__ = (Index("ix_user_alert_dismissals_user_key", "user_id", "dismiss_key"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    dismiss_key = Column(String(255), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class Notification(Base):
    """Thông báo in-app cho người dùng"""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=True)
    notification_type = Column(String(50), nullable=False, index=True)  # alert, info, warning
    severity = Column(String(20), default="info")  # info, warning, high, critical
    title = Column(UnicodeText if _use_unicode else Text, nullable=False)
    message = Column(UnicodeText if _use_unicode else Text, nullable=True)
    is_read = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    user = relationship("User")
    topic = relationship("Topic")


class CrawlRun(Base):
    """Audit log cho mỗi vòng crawl/auto-pilot"""
    __tablename__ = "crawl_runs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False, index=True)
    trigger_type = Column(String(30), nullable=False, index=True)  # setup | refresh | autopilot | manual
    status = Column(String(20), nullable=False, default="running", index=True)  # running | success | partial | failed

    selected_urls_json = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array
    failed_urls_json = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array

    total_candidates = Column(Integer, default=0)
    selected_urls_count = Column(Integer, default=0)
    crawled_success_count = Column(Integer, default=0)
    crawled_failed_count = Column(Integer, default=0)
    comments_count = Column(Integer, default=0)
    fallback_saved_count = Column(Integer, default=0)

    error_message = Column(UnicodeText if _use_unicode else Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    topic = relationship("Topic", back_populates="crawl_runs")


class MonitoredPage(Base):
    """Fanpage / Group / Shop đang được giám sát tự động"""
    __tablename__ = "monitored_pages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(Unicode(255) if _use_unicode else String(255), nullable=False)
    url = Column(String(500), nullable=False)
    normalized_url = Column(String(500), nullable=False, index=True)
    page_type = Column(String(30), nullable=False, default="fanpage", index=True)
    avatar_url = Column(String(500), nullable=True)
    description = Column(UnicodeText if _use_unicode else Text, nullable=True)

    monitor_interval_minutes = Column(Integer, default=3)
    max_posts_per_scan = Column(Integer, default=30, server_default="30")
    retention_days = Column(Integer, default=30)
    last_scanned_at = Column(DateTime(timezone=True), nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    scan_status = Column(String(30), nullable=True)
    scan_message = Column(UnicodeText if _use_unicode else Text, nullable=True)
    scan_found_count = Column(Integer, default=0)
    scan_started_at = Column(DateTime(timezone=True), nullable=True)
    scan_finished_at = Column(DateTime(timezone=True), nullable=True)
    crawl_duration_seconds = Column(Float, nullable=True)
    latest_posts_count = Column(Integer, default=0)
    last_error_code = Column(String(50), nullable=True)
    health_status = Column(String(50), nullable=True)
    total_posts = Column(Integer, default=0)
    is_active = Column(Boolean(), default=True, index=True)
    # True: dữ liệu từ REPUTA_SOCIAL_DEMO_MODE (minh họa), không phải crawl thật
    is_demo_data = Column(Boolean(), default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User")
    posts = relationship("MonitoredPost", back_populates="page", cascade="all, delete-orphan")


class MonitoredPost(Base):
    """Bài viết phát hiện từ một MonitoredPage"""
    __tablename__ = "monitored_posts"

    id = Column(Integer, primary_key=True, index=True)
    page_id = Column(Integer, ForeignKey("monitored_pages.id"), nullable=False, index=True)
    platform = Column(String(30), nullable=True, index=True)
    post_url = Column(String(500), nullable=False, index=True)
    fb_post_id = Column(String(120), nullable=True, index=True)
    content_text = Column(UnicodeText if _use_unicode else Text, nullable=True)
    image_urls = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON array of image URLs
    media_items_json = Column(UnicodeText if _use_unicode else Text, nullable=True)  # JSON [{type,url,order,...}]
    author_name = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    like_count = Column(Integer, nullable=True)
    share_count = Column(Integer, nullable=True)
    view_count = Column(Integer, nullable=True)

    sentiment = Column(String(20), default="neutral", index=True)
    sentiment_score = Column(Float, nullable=True)
    emotion_label = Column(String(50), nullable=True)

    total_comments = Column(Integer, default=0)
    positive_count = Column(Integer, default=0)
    negative_count = Column(Integer, default=0)
    neutral_count = Column(Integer, default=0)

    risk_score = Column(Float, default=0.0)
    risk_level = Column(String(20), default="LOW")
    ai_summary = Column(UnicodeText if _use_unicode else Text, nullable=True)

    last_comment_scan_at = Column(DateTime(timezone=True), nullable=True)
    is_alerted = Column(Boolean(), default=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    page = relationship("MonitoredPage", back_populates="posts")
    comments = relationship("PageComment", back_populates="post", cascade="all, delete-orphan")

    @property
    def media_items(self):
        """Structured gallery for API (Pydantic `from_attributes`)."""
        import json
        raw = self.media_items_json
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception:
            return []


class PageComment(Base):
    """Bình luận trên một bài viết được giám sát"""
    __tablename__ = "page_comments"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("monitored_posts.id"), nullable=False, index=True)
    comment_text = Column(UnicodeText if _use_unicode else Text, nullable=False)
    username = Column(Unicode(255) if _use_unicode else String(255), nullable=True)
    like_count = Column(Integer, default=0)
    reply_count = Column(Integer, default=0)
    sentiment = Column(String(20), nullable=False, default="neutral", index=True)
    sentiment_score = Column(Float, nullable=True)
    emotion_label = Column(String(50), nullable=True)
    comment_hash = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)

    post = relationship("MonitoredPost", back_populates="comments")


class HeatAlertInsight(Base):
    """Insight chẩn đoán cảnh báo nóng (cache, gắn bài giám sát)."""
    __tablename__ = "heat_alert_insights"
    __table_args__ = (
        UniqueConstraint("user_id", "monitored_post_id", "window_days", name="uq_heat_insight_scope"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    alert_id = Column(Integer, ForeignKey("alerts_v2.id"), nullable=True, index=True)
    monitored_post_id = Column(Integer, ForeignKey("monitored_posts.id"), nullable=False, index=True)
    window_days = Column(Integer, nullable=False, default=7)
    sample_analyzed_count = Column(Integer, default=0)
    sample_pool_count = Column(Integer, default=0)
    payload_json = Column(Text, nullable=False)
    payload_version = Column(Integer, default=1, nullable=False)
    sample_comment_fingerprint = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
