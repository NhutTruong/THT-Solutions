from __future__ import annotations

from datetime import datetime, timedelta
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.auth import get_password_hash
from backend.database import SessionLocal, init_db
from backend.models import (
    User,
    Topic,
    NewsArticle,
    Comment,
    MonitoredPage,
)


def _seed_user_and_topic(db: Session) -> tuple[User, Topic]:
    user = db.query(User).filter(User.email == "demo@reputa.local").first()
    if not user:
        user = User(
            email="demo@reputa.local",
            hashed_password=get_password_hash("demo123456"),
            full_name="Demo User",
            is_active=True,
        )
        db.add(user)
        db.flush()

    topic = db.query(Topic).filter(
        Topic.user_id == user.id,
        Topic.name == "Demo thương hiệu",
    ).first()
    if not topic:
        topic = Topic(
            user_id=user.id,
            name="Demo thương hiệu",
            main_keyword="sản phẩm demo",
            related_keywords='["dịch vụ", "khách hàng", "đánh giá"]',
            monitor_platforms='["news","facebook","tiktok","instagram"]',
            auto_monitor_enabled=True,
            auto_monitor_interval_minutes=5,
            is_active=True,
        )
        db.add(topic)
        db.flush()
    return user, topic


def _seed_news(db, topic: Topic) -> None:
    base_url = "https://demo.local/news"
    for i in range(1, 4):
        url = f"{base_url}-{i}"
        exists = db.query(NewsArticle).filter(NewsArticle.source_url == url).first()
        if exists:
            continue
        sentiment = "negative" if i == 2 else "positive" if i == 1 else "neutral"
        article = NewsArticle(
            topic_id=topic.id,
            title=f"Tin demo {i}: phản hồi cộng đồng về sản phẩm",
            content=f"Nội dung bài demo {i}. Cộng đồng đang thảo luận về chất lượng và trải nghiệm.",
            summary="Bài viết demo để hiển thị Dashboard/Alerts.",
            source="demo-news",
            source_url=url,
            sentiment=sentiment,
            sentiment_score=0.72 if sentiment == "positive" else 0.35 if sentiment == "negative" else 0.5,
            emotion_label="joy" if sentiment == "positive" else "anger" if sentiment == "negative" else "neutral",
            created_at=datetime.utcnow() - timedelta(days=3 - i),
        )
        db.add(article)
        db.flush()
        for j in range(1, 6):
            c_sent = "negative" if sentiment == "negative" and j <= 3 else "positive" if sentiment == "positive" and j <= 3 else "neutral"
            db.add(
                Comment(
                    news_article_id=article.id,
                    source="demo-news",
                    article_url=url,
                    comment_text=f"Bình luận demo {j} cho bài {i}.",
                    username=f"user{j}",
                    like_count=j,
                    reply_count=max(0, j - 1),
                    sentiment=c_sent,
                    sentiment_score=0.78 if c_sent == "positive" else 0.28 if c_sent == "negative" else 0.5,
                    emotion_label="joy" if c_sent == "positive" else "anger" if c_sent == "negative" else "neutral",
                    comment_hash=f"demo-news-{i}-{j}",
                    created_at=datetime.utcnow() - timedelta(hours=8 - j),
                )
            )


def _purge_demo_shop_monitored_pages(db: Session) -> int:
    """
    Gỡ nguồn Facebook demo.shop (seed cũ) — tránh scheduler tự crawl login_wall mỗi lần chạy app.
    Xóa MonitoredPage khớp URL; cascade ORM xóa MonitoredPost + PageComment.
    """
    pages = (
        db.query(MonitoredPage)
        .filter(
            or_(
                MonitoredPage.normalized_url.ilike("%demo.shop%"),
                MonitoredPage.url.ilike("%demo.shop%"),
            )
        )
        .all()
    )
    removed = 0
    for p in pages:
        db.delete(p)
        removed += 1
    return removed


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        user, topic = _seed_user_and_topic(db)
        _seed_news(db, topic)
        n_rm = _purge_demo_shop_monitored_pages(db)
        if n_rm:
            print(f"Đã gỡ {n_rm} nguồn giám sát demo.shop (không còn tự crawl Facebook demo).")
        db.commit()
        print("Seed demo thành công.")
        print("User demo: demo@reputa.local / demo123456")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
