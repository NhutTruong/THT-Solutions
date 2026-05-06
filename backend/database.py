"""
Database configuration and session management
"""
from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import NullPool
import os
from pathlib import Path

from backend.config import settings

# Base class for models
Base = declarative_base()

# Connection args
connect_args = {}
engine_kwargs = {
    "pool_pre_ping": True,
    "echo": False
}

if settings.DATABASE_URL.startswith("sqlite"):
    # NullPool: mỗi Session một connection riêng, đóng khi đóng session — tránh StaticPool
    # một connection chung bị đóng/commit giữa chừng khi đa luồng (UI + autopilot + monitor).
    # timeout: giây chờ sqlite3_busy_handler (đồng bộ với PRAGMA busy_timeout bên dưới).
    connect_args = {"check_same_thread": False, "timeout": 60}
    engine_kwargs["poolclass"] = NullPool
elif settings.DATABASE_URL.startswith("mssql+pyodbc"):
    connect_args = {
        "fast_executemany": True,
        "timeout": 30
    }
    engine_kwargs.update({
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 3600
    })
elif settings.DATABASE_URL.startswith("postgresql"):
    engine_kwargs.update({
        "pool_size": 10,
        "max_overflow": 20
    })

# Create engine
engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs
)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        # Keep integrity and reduce write-lock contention in background schedulers.
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=60000;")
        cursor.close()

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """Dependency for getting database session"""
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            if db.in_transaction():
                db.rollback()
        except Exception:
            pass
        try:
            db.close()
        except Exception:
            pass


def init_db():
    """Initialize database tables"""
    # Ensure all model classes are imported and registered to Base.metadata
    import backend.models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _migrate_sqlite()
def _sqlite_has_column(table: str, column: str) -> bool:
    if not settings.DATABASE_URL.startswith("sqlite"):
        return True
    with engine.connect() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table});")).fetchall()
    return any(r[1] == column for r in rows)
def _sqlite_add_column(table: str, column: str, ddl: str) -> None:
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    with engine.connect() as conn:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl};"))
def _sqlite_has_table(table: str) -> bool:
    if not settings.DATABASE_URL.startswith("sqlite"):
        return True
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name=:table"),
            {"table": table}
        ).fetchall()
    return len(rows) > 0
def _sqlite_create_comments() -> None:
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    ddl = """
    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY,
        news_article_id INTEGER NOT NULL,
        source VARCHAR(50) NOT NULL,
        article_url VARCHAR(500) NOT NULL,
        comment_text TEXT NOT NULL,
        username VARCHAR(255),
        like_count INTEGER DEFAULT 0,
        reply_count INTEGER DEFAULT 0,
        created_at DATETIME,
        sentiment VARCHAR(20) NOT NULL,
        sentiment_score FLOAT,
        comment_hash VARCHAR(64) NOT NULL,
        FOREIGN KEY(news_article_id) REFERENCES news_articles (id)
    );
    """
    with engine.connect() as conn:
        conn.execute(text(ddl))
def _migrate_sqlite() -> None:
    """
    Lightweight migration for demo SQLite DB.
    """
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    try:
        if not _sqlite_has_column("topics", "negative_threshold"):
            _sqlite_add_column("topics", "negative_threshold", "FLOAT DEFAULT 0.3")
        if not _sqlite_has_column("news_articles", "content_hash"):
            _sqlite_add_column("news_articles", "content_hash", "VARCHAR(64)")
        if not _sqlite_has_table("comments"):
            _sqlite_create_comments()
        if not _sqlite_has_column("comments", "username"):
            _sqlite_add_column("comments", "username", "VARCHAR(255)")
        if not _sqlite_has_column("topics", "intent_keywords"):
            _sqlite_add_column("topics", "intent_keywords", "TEXT")
        if not _sqlite_has_column("topics", "monitor_platforms"):
            _sqlite_add_column("topics", "monitor_platforms", "TEXT")
        if not _sqlite_has_column("topics", "auto_monitor_enabled"):
            _sqlite_add_column("topics", "auto_monitor_enabled", "BOOLEAN DEFAULT 0")
        if not _sqlite_has_column("topics", "auto_monitor_interval_minutes"):
            _sqlite_add_column("topics", "auto_monitor_interval_minutes", "INTEGER DEFAULT 15")
        if not _sqlite_has_column("topics", "last_auto_crawled_at"):
            _sqlite_add_column("topics", "last_auto_crawled_at", "DATETIME")

        # emotion_label on articles, comments, analysis_history
        if not _sqlite_has_column("news_articles", "emotion_label"):
            _sqlite_add_column("news_articles", "emotion_label", "VARCHAR(50)")
        if not _sqlite_has_column("news_articles", "relevance_score"):
            _sqlite_add_column("news_articles", "relevance_score", "FLOAT")
        if not _sqlite_has_column("news_articles", "relevance_meta"):
            _sqlite_add_column("news_articles", "relevance_meta", "TEXT")
        if not _sqlite_has_column("comments", "emotion_label"):
            _sqlite_add_column("comments", "emotion_label", "VARCHAR(50)")
        if not _sqlite_has_column("analysis_history", "emotion_label"):
            _sqlite_add_column("analysis_history", "emotion_label", "VARCHAR(50)")

        if not _sqlite_has_table("url_analysis_history"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS url_analysis_history (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        url VARCHAR(1000) NOT NULL,
                        canonical_url VARCHAR(1000),
                        title TEXT,
                        content_preview TEXT,
                        platform VARCHAR(50),
                        source_name VARCHAR(255),
                        crawl_status VARCHAR(30),
                        data_quality VARCHAR(50),
                        sentiment VARCHAR(20),
                        sentiment_score FLOAT,
                        emotion_label VARCHAR(50),
                        risk_level VARCHAR(20),
                        risk_score FLOAT,
                        summary TEXT,
                        metrics_json TEXT,
                        ai_analysis_json TEXT,
                        response_json TEXT,
                        analyzed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                """))

        # user_id on alerts_v2
        if not _sqlite_has_column("alerts_v2", "user_id"):
            _sqlite_add_column("alerts_v2", "user_id", "INTEGER REFERENCES users(id)")

        # monitored_pages / monitored_posts / page_comments tables
        if not _sqlite_has_table("monitored_pages"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS monitored_pages (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        name VARCHAR(255) NOT NULL,
                        url VARCHAR(500) NOT NULL,
                        normalized_url VARCHAR(500) NOT NULL,
                        page_type VARCHAR(30) NOT NULL DEFAULT 'fanpage',
                        avatar_url VARCHAR(500),
                        description TEXT,
                        monitor_interval_minutes INTEGER DEFAULT 3,
                        max_posts_per_scan INTEGER DEFAULT 30,
                        retention_days INTEGER DEFAULT 30,
                        last_scanned_at DATETIME,
                        last_success_at DATETIME,
                        scan_status VARCHAR(30),
                        scan_message TEXT,
                        scan_found_count INTEGER DEFAULT 0,
                        scan_started_at DATETIME,
                        scan_finished_at DATETIME,
                        crawl_duration_seconds FLOAT,
                        latest_posts_count INTEGER DEFAULT 0,
                        last_error_code VARCHAR(50),
                        health_status VARCHAR(50),
                        total_posts INTEGER DEFAULT 0,
                        is_active BOOLEAN DEFAULT 1,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                """))

        if _sqlite_has_table("monitored_pages"):
            with engine.connect() as conn:
                cols = [r[1] for r in conn.execute(text("PRAGMA table_info(monitored_pages)")).fetchall()]
                for name, ddl in (
                    ("scan_status", "VARCHAR(30)"),
                    ("scan_message", "TEXT"),
                    ("scan_found_count", "INTEGER DEFAULT 0"),
                    ("scan_started_at", "DATETIME"),
                    ("scan_finished_at", "DATETIME"),
                    ("last_success_at", "DATETIME"),
                    ("crawl_duration_seconds", "FLOAT"),
                    ("latest_posts_count", "INTEGER DEFAULT 0"),
                    ("last_error_code", "VARCHAR(50)"),
                    ("health_status", "VARCHAR(50)"),
                    ("is_demo_data", "BOOLEAN DEFAULT 0"),
                ):
                    if name not in cols:
                        conn.execute(text(f"ALTER TABLE monitored_pages ADD COLUMN {name} {ddl}"))
                conn.commit()

        if not _sqlite_has_table("monitored_posts"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS monitored_posts (
                        id INTEGER PRIMARY KEY,
                        page_id INTEGER NOT NULL REFERENCES monitored_pages(id),
                        platform VARCHAR(30),
                        post_url VARCHAR(500) NOT NULL,
                        fb_post_id VARCHAR(120),
                        content_text TEXT,
                        author_name VARCHAR(255),
                        posted_at DATETIME,
                        like_count INTEGER,
                        share_count INTEGER,
                        view_count INTEGER,
                        sentiment VARCHAR(20) DEFAULT 'neutral',
                        sentiment_score FLOAT,
                        emotion_label VARCHAR(50),
                        total_comments INTEGER DEFAULT 0,
                        positive_count INTEGER DEFAULT 0,
                        negative_count INTEGER DEFAULT 0,
                        neutral_count INTEGER DEFAULT 0,
                        risk_score FLOAT DEFAULT 0.0,
                        risk_level VARCHAR(20) DEFAULT 'LOW',
                        ai_summary TEXT,
                        last_comment_scan_at DATETIME,
                        is_alerted BOOLEAN DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                """))

        # Add image_urls column if missing
        if _sqlite_has_table("monitored_posts"):
            with engine.connect() as conn:
                cols = [r[1] for r in conn.execute(text("PRAGMA table_info(monitored_posts)")).fetchall()]
                if "image_urls" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN image_urls TEXT"))
                if "platform" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN platform VARCHAR(30)"))
                if "like_count" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN like_count INTEGER"))
                if "share_count" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN share_count INTEGER"))
                if "view_count" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN view_count INTEGER"))
                if "media_items_json" not in cols:
                    conn.execute(text("ALTER TABLE monitored_posts ADD COLUMN media_items_json TEXT"))
                conn.commit()

        if not _sqlite_has_table("user_alert_dismissals"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS user_alert_dismissals (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        dismiss_key VARCHAR(255) NOT NULL,
                        expires_at DATETIME NOT NULL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    );
                """))
                conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS ix_user_alert_dismissals_user_key "
                    "ON user_alert_dismissals (user_id, dismiss_key);"
                ))
                conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS ix_user_alert_dismissals_expires "
                    "ON user_alert_dismissals (expires_at);"
                ))
                conn.commit()

        if not _sqlite_has_table("page_comments"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS page_comments (
                        id INTEGER PRIMARY KEY,
                        post_id INTEGER NOT NULL REFERENCES monitored_posts(id),
                        comment_text TEXT NOT NULL,
                        username VARCHAR(255),
                        like_count INTEGER DEFAULT 0,
                        reply_count INTEGER DEFAULT 0,
                        sentiment VARCHAR(20) NOT NULL DEFAULT 'neutral',
                        sentiment_score FLOAT,
                        emotion_label VARCHAR(50),
                        comment_hash VARCHAR(64) NOT NULL,
                        created_at DATETIME
                    );
                """))

    except Exception:
        pass