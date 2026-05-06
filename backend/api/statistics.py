"""
Statistics API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List
from datetime import datetime, timedelta

from backend.database import get_db
from backend.models import User, Topic, NewsArticle, Comment
from backend.schemas import StatisticsOut, DashboardOut
from backend.auth import get_current_active_user

router = APIRouter(prefix="/statistics", tags=["Statistics"])


@router.get("/topics/{topic_id}", response_model=StatisticsOut)
async def get_topic_statistics(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365)
):
    """Lấy thống kê của chủ đề"""
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Total articles
    total_articles = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Count by sentiment
    positive_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.sentiment == "positive",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    neutral_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.sentiment == "neutral",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    negative_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.sentiment == "negative",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Calculate percentages
    if total_articles > 0:
        positive_percentage = (positive_count / total_articles) * 100
        neutral_percentage = (neutral_count / total_articles) * 100
        negative_percentage = (negative_count / total_articles) * 100
    else:
        positive_percentage = neutral_percentage = negative_percentage = 0.0
    
    # Statistics by source
    source_stats = db.query(
        NewsArticle.source,
        func.count(NewsArticle.id).label('count')
    ).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= start_date
    ).group_by(NewsArticle.source).all()
    
    articles_by_source = {source: count for source, count in source_stats}
    
    # Statistics by day
    daily_stats = db.query(
        func.date(NewsArticle.created_at).label('date'),
        func.count(NewsArticle.id).label('count')
    ).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= start_date
    ).group_by(func.date(NewsArticle.created_at)).order_by('date').all()
    
    articles_by_day = [
        {"date": date.isoformat() if isinstance(date, datetime) else str(date), "count": count}
        for date, count in daily_stats
    ]
    
    # Top sources
    top_sources = [
        {"source": source, "count": count}
        for source, count in sorted(source_stats, key=lambda x: x[1], reverse=True)[:10]
    ]
    
    return StatisticsOut(
        total_articles=total_articles,
        positive_count=positive_count,
        neutral_count=neutral_count,
        negative_count=negative_count,
        positive_percentage=round(positive_percentage, 2),
        neutral_percentage=round(neutral_percentage, 2),
        negative_percentage=round(negative_percentage, 2),
        articles_by_source=articles_by_source,
        articles_by_day=articles_by_day,
        top_sources=top_sources
    )


@router.get("/dashboard", response_model=DashboardOut)
async def get_dashboard(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365)
):
    """Lấy tổng quan dashboard"""
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Total topics
    total_topics = db.query(func.count(Topic.id)).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).scalar()
    
    # Total articles
    total_articles = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Count by sentiment
    positive_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "positive",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    neutral_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "neutral",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    negative_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "negative",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Top topics
    topic_stats = db.query(
        Topic.id,
        Topic.name,
        func.count(NewsArticle.id).label('news_count')
    ).outerjoin(NewsArticle).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).group_by(Topic.id, Topic.name).order_by(
        func.count(NewsArticle.id).desc()
    ).limit(10).all()
    
    top_topics = [
        {"id": topic_id, "name": name, "news_count": count}
        for topic_id, name, count in topic_stats
    ]
    
    # Articles by day (trend)
    daily_stats = db.query(
        func.date(NewsArticle.created_at).label('date'),
        func.count(NewsArticle.id).label('count')
    ).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date
    ).group_by(func.date(NewsArticle.created_at)).order_by('date').all()

    articles_by_day = [
        {"date": date.isoformat() if isinstance(date, datetime) else str(date), "count": count}
        for date, count in daily_stats
    ]

    return DashboardOut(
        total_topics=total_topics,
        total_articles=total_articles,
        positive_count=positive_count,
        neutral_count=neutral_count,
        negative_count=negative_count,
        top_topics=top_topics,
        period_days=days,
        articles_by_day=articles_by_day
    )


@router.get("/dashboard/public", response_model=DashboardOut)
async def get_dashboard_public(
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365)
):
    """Lấy tổng quan dashboard (không cần authentication - cho demo)"""
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Total topics (all users)
    total_topics = db.query(func.count(Topic.id)).filter(
        Topic.is_active == True
    ).scalar()
    
    # Total articles (all users)
    total_articles = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Count by sentiment (all users)
    positive_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.sentiment == "positive",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    neutral_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.sentiment == "neutral",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    negative_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.sentiment == "negative",
        NewsArticle.created_at >= start_date
    ).scalar()
    
    # Top topics (all users)
    topic_stats = db.query(
        Topic.id,
        Topic.name,
        func.count(NewsArticle.id).label('news_count')
    ).outerjoin(NewsArticle).filter(
        Topic.is_active == True
    ).group_by(Topic.id, Topic.name).order_by(
        func.count(NewsArticle.id).desc()
    ).limit(10).all()
    
    top_topics = [
        {"id": topic_id, "name": name, "news_count": count}
        for topic_id, name, count in topic_stats
    ]
    
    return DashboardOut(
        total_topics=total_topics,
        total_articles=total_articles,
        positive_count=positive_count,
        neutral_count=neutral_count,
        negative_count=negative_count,
        top_topics=top_topics,
        period_days=days
    )


@router.get("/topics/{topic_id}/timeline")
async def get_topic_sentiment_timeline(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365),
):
    """Sentiment trend over time for a specific topic."""
    topic = db.query(Topic).filter(Topic.id == topic_id, Topic.user_id == current_user.id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    start_date = datetime.utcnow() - timedelta(days=days)
    rows = db.query(
        func.date(NewsArticle.created_at).label("day"),
        NewsArticle.sentiment,
        func.count(NewsArticle.id).label("cnt"),
    ).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= start_date,
    ).group_by(func.date(NewsArticle.created_at), NewsArticle.sentiment).order_by("day").all()

    day_map = {}
    for day, sentiment, cnt in rows:
        ds = day.isoformat() if isinstance(day, datetime) else str(day)
        if ds not in day_map:
            day_map[ds] = {"date": ds, "positive": 0, "neutral": 0, "negative": 0, "total": 0}
        if sentiment in ("positive", "neutral", "negative"):
            day_map[ds][sentiment] = cnt
        day_map[ds]["total"] += cnt

    comments = db.query(Comment).join(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        Comment.sentiment == "negative",
        Comment.created_at >= start_date if Comment.created_at else True,
    ).order_by(Comment.created_at.desc()).limit(20).all()

    highlight_comments = [
        {
            "text": c.comment_text[:200] if c.comment_text else "",
            "sentiment": c.sentiment,
            "username": c.username or "Ẩn danh",
            "created_at": c.created_at.isoformat() if c.created_at else "",
        }
        for c in comments
    ]

    return {
        "topic_id": topic_id,
        "topic_name": topic.name,
        "days": days,
        "timeline": list(day_map.values()),
        "highlight_comments": highlight_comments,
    }
