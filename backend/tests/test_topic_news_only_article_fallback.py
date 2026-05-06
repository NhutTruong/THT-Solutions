"""Chủ đề chỉ báo tin: không đủ BL → fallback chỉ báo theo sentiment bài báo."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.models import Alert, Comment, NewsArticle, Notification, Topic, User
from backend.services.topic_alert_engine import evaluate_topic_alerts


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False})
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


def _seed_news_only_topic(session, *, n_art: int, n_neg_art: int, n_comments: int = 0):
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=3)
    u = User(email="topicfb@test.local", hashed_password="x")
    session.add(u)
    session.flush()
    t = Topic(
        user_id=u.id,
        name="Test chỉ báo",
        main_keyword="x",
        monitor_platforms=json.dumps(["news"]),
        negative_threshold=0.3,
        is_active=True,
    )
    session.add(t)
    session.flush()
    neg_left = n_neg_art
    for i in range(n_art):
        sent = "negative" if neg_left > 0 else "neutral"
        if neg_left > 0:
            neg_left -= 1
        a = NewsArticle(
            topic_id=t.id,
            title=f"Tin {i}",
            source="demo",
            source_url=f"https://demo.example/t/{t.id}-{i}",
            sentiment=sent,
            created_at=window_start + timedelta(minutes=i),
        )
        session.add(a)
    session.commit()
    return u, t, now


def test_news_only_zero_comments_article_fallback_fires(db_session):
    u, topic, _now = _seed_news_only_topic(db_session, n_art=6, n_neg_art=4)
    count, diag = evaluate_topic_alerts(
        db_session,
        u,
        days=7,
        min_count=5,
        spike_ratio=1.5,
        persist=True,
    )
    assert count == 1
    assert any(d.get("metrics", {}).get("article_total") == 6 for d in diag)
    row = (
        db_session.query(Alert)
        .filter(Alert.topic_id == topic.id, Alert.alert_type == "news_article_fallback")
        .first()
    )
    assert row is not None
    n = db_session.query(Notification).filter(Notification.topic_id == topic.id).first()
    assert n is not None
    assert (n.notification_type or "") == "alert"


def test_news_only_enough_comments_no_article_fallback_when_bl_ratio_low(db_session):
    """Đủ BL nhưng tỉ lệ KG mạng thấp → không được dùng tin làm chỉ báo thay."""
    u, topic, now = _seed_news_only_topic(db_session, n_art=8, n_neg_art=8)
    articles = db_session.query(NewsArticle).filter(NewsArticle.topic_id == topic.id).all()
    ts = now - timedelta(days=2)
    for i in range(5):
        a = articles[i % len(articles)]
        db_session.add(
            Comment(
                news_article_id=a.id,
                source="demo",
                article_url=a.source_url or "",
                comment_text=f"Neutral comment {i} OK discussion",
                comment_hash=f"h{i}",
                sentiment="neutral",
                created_at=ts + timedelta(seconds=i),
            )
        )
    db_session.commit()
    count, diag = evaluate_topic_alerts(
        db_session,
        u,
        days=7,
        min_count=5,
        spike_ratio=1.5,
        persist=True,
    )
    assert count == 0
    entry = next((d for d in diag if d.get("topic_id") == topic.id), None)
    assert entry is not None
    assert "đủ BL" in (entry.get("silence_reason") or "")