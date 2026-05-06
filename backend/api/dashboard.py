"""
Dashboard summary endpoints – War Room with sentiment timeline, trending keywords, risk.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, case, literal_column
from datetime import datetime, timedelta
from collections import Counter
import re
from typing import Any
import time

from backend.database import get_db
from backend.models import (
    User,
    Topic,
    NewsArticle,
    Comment,
    Alert,
    Notification,
    MonitoredPage,
    MonitoredPost,
    PageComment,
)
from backend.schemas import DashboardSummaryOut
from backend.auth import get_current_active_user
from backend.services.ml_service import ml_service
from backend.services.ai_insight_service import executive_summary

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
_DASHBOARD_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_DASHBOARD_TTL_SECONDS = 75
_SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}

_VI_STOPWORDS = {
    "và", "của", "là", "có", "cho", "được", "với", "trong", "từ", "này",
    "những", "một", "các", "đã", "sẽ", "đang", "không", "nhưng", "về",
    "theo", "trên", "khi", "đến", "người", "tại", "như", "hay", "cũng",
    "thì", "nếu", "bị", "để", "vào", "ra", "lại", "nhiều", "hơn", "rất",
    "còn", "nên", "mà", "thể", "sau", "đó", "họ", "năm", "ngày", "việc",
    "qua", "bao", "giờ", "nào", "đây", "ông", "bà", "anh", "chị",
}


def _extract_trending_kw(db: Session, user_id: int, start_date: datetime, limit: int = 20) -> list[dict]:
    articles = db.query(NewsArticle.title).join(Topic).filter(
        Topic.user_id == user_id,
        NewsArticle.created_at >= start_date,
    ).limit(500).all()

    word_freq: Counter = Counter()
    for (title,) in articles:
        if not title:
            continue
        words = re.findall(r'[a-zA-ZÀ-ỹ]{3,}', title.lower())
        for w in words:
            if w not in _VI_STOPWORDS and len(w) >= 3:
                word_freq[w] += 1

    return [{"keyword": kw, "count": cnt} for kw, cnt in word_freq.most_common(limit)]


def _build_sentiment_timeline(db: Session, user_id: int, start_date: datetime) -> list[dict]:
    rows = db.query(
        func.date(NewsArticle.created_at).label("day"),
        NewsArticle.sentiment,
        func.count(NewsArticle.id).label("cnt"),
    ).join(Topic).filter(
        Topic.user_id == user_id,
        NewsArticle.created_at >= start_date,
    ).group_by(
        func.date(NewsArticle.created_at),
        NewsArticle.sentiment,
    ).order_by("day").all()

    day_map: dict[str, dict] = {}
    for day, sentiment, cnt in rows:
        ds = day.isoformat() if isinstance(day, datetime) else str(day)
        if ds not in day_map:
            day_map[ds] = {"date": ds, "positive": 0, "neutral": 0, "negative": 0, "total": 0}
        if sentiment in ("positive", "neutral", "negative"):
            day_map[ds][sentiment] = cnt
        day_map[ds]["total"] += cnt

    return list(day_map.values())


def _merge_day_counts(*series: list[tuple[Any, int]]) -> list[dict[str, Any]]:
    day_map: dict[str, int] = {}
    for rows in series:
        for day, count in rows:
            ds = day.isoformat() if isinstance(day, datetime) else str(day)
            day_map[ds] = day_map.get(ds, 0) + int(count or 0)
    return [{"date": d, "count": day_map[d]} for d in sorted(day_map.keys())]


def _confidence_and_coverage(total_items: int, sources: int, window_days: int) -> dict[str, Any]:
    volume_score = min(1.0, total_items / 250.0)
    source_score = min(1.0, sources / 15.0)
    coverage_24h = min(100.0, round((total_items / max(1, window_days)) * 5.0, 2))
    coverage_7d = min(100.0, round((total_items / max(1, window_days)) * 20.0, 2))
    score = round(min(0.99, max(0.05, 0.62 * volume_score + 0.38 * source_score)), 3)
    level = "high" if score >= 0.72 else "medium" if score >= 0.45 else "low"
    return {
        "confidence_level": level,
        "confidence_score": score,
        "coverage_24h_pct": coverage_24h,
        "coverage_7d_pct": coverage_7d,
        "sample_size": total_items,
        "sources": sources,
    }


def _build_ai_brief(
    *,
    total_items: int,
    negative_count: int,
    risk_level: str,
    open_alerts: int,
    top_topic_name: str,
    trend_delta_pct: float,
) -> dict[str, Any]:
    neg_ratio = (negative_count / max(1, total_items)) * 100.0
    lines = [
        f"Tổng quan hệ thống ghi nhận {total_items} nội dung trong kỳ theo dõi.",
        f"Tỷ lệ tiêu cực hiện ở mức {neg_ratio:.1f}%, rủi ro tổng quan {risk_level}.",
        f"Có {open_alerts} cảnh báo đang mở; ưu tiên xử lý nguồn có mức độ lan truyền cao.",
        f"Điểm nóng hiện tại tập trung ở {top_topic_name or 'nhóm chủ đề chưa định danh rõ'}.",
        f"So với kỳ trước, lưu lượng thảo luận {'tăng' if trend_delta_pct >= 0 else 'giảm'} {abs(trend_delta_pct):.1f}%.",
        "Khuyến nghị: xử lý tín hiệu tiêu cực trước, đồng thời duy trì nội dung tích cực có bằng chứng.",
    ]
    if total_items < 20:
        lines.append("Lưu ý dữ liệu còn mỏng, nên mở rộng nguồn để tăng độ tin cậy kết luận.")
    return {
        "source": "rule_based",
        "daily_executive_brief": lines[:7],
    }


def _topic_comment_counts_map(db: Session, user_id: int, start_date: datetime) -> dict[int, int]:
    rows = (
        db.query(
            NewsArticle.topic_id,
            func.count(Comment.id).label("comments_count"),
        )
        .join(Comment, Comment.news_article_id == NewsArticle.id)
        .join(Topic, Topic.id == NewsArticle.topic_id)
        .filter(
            Topic.user_id == user_id,
            NewsArticle.created_at >= start_date,
            Comment.created_at >= start_date,
        )
        .group_by(NewsArticle.topic_id)
        .all()
    )
    out: dict[int, int] = {}
    for topic_id, comments_count in rows:
        if topic_id:
            out[int(topic_id)] = int(comments_count or 0)
    return out


@router.get("/summary", response_model=DashboardSummaryOut)
async def get_dashboard_summary(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365),
):
    start_date = datetime.utcnow() - timedelta(days=days)
    prev_start = start_date - timedelta(days=days)

    total_topics = db.query(func.count(Topic.id)).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).scalar() or 0

    total_articles = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date
    ).scalar() or 0

    positive_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "positive",
        NewsArticle.created_at >= start_date
    ).scalar() or 0

    neutral_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "neutral",
        NewsArticle.created_at >= start_date
    ).scalar() or 0

    negative_count = db.query(func.count(NewsArticle.id)).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.sentiment == "negative",
        NewsArticle.created_at >= start_date
    ).scalar() or 0

    monitored_pages_count = db.query(func.count(MonitoredPage.id)).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPage.is_active == True,
    ).scalar() or 0
    monitored_posts_count = db.query(func.count(MonitoredPost.id)).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.created_at >= start_date,
    ).scalar() or 0
    monitored_positive_posts = db.query(func.count(MonitoredPost.id)).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.sentiment == "positive",
        MonitoredPost.created_at >= start_date,
    ).scalar() or 0
    monitored_neutral_posts = db.query(func.count(MonitoredPost.id)).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.sentiment == "neutral",
        MonitoredPost.created_at >= start_date,
    ).scalar() or 0
    monitored_negative_posts = db.query(func.count(MonitoredPost.id)).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.sentiment == "negative",
        MonitoredPost.created_at >= start_date,
    ).scalar() or 0
    monitored_comments_count = db.query(func.count(PageComment.id)).join(MonitoredPost).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.created_at >= start_date,
    ).scalar() or 0

    combined_total_items = total_articles + monitored_posts_count
    combined_positive = positive_count + monitored_positive_posts
    combined_neutral = neutral_count + monitored_neutral_posts
    combined_negative = negative_count + monitored_negative_posts

    if combined_total_items > 0:
        positive_percentage = (combined_positive / combined_total_items) * 100
        neutral_percentage = (combined_neutral / combined_total_items) * 100
        negative_percentage = (combined_negative / combined_total_items) * 100
    else:
        positive_percentage = neutral_percentage = negative_percentage = 0.0

    # Top Topics
    topic_stats = db.query(
        Topic.id, Topic.name,
        func.count(NewsArticle.id).label('news_count')
    ).outerjoin(NewsArticle).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).group_by(Topic.id, Topic.name).order_by(
        func.count(NewsArticle.id).desc()
    ).limit(10).all()

    top_topics = [{"id": t_id, "name": name, "news_count": count} for t_id, name, count in topic_stats]

    # Articles by Day
    daily_news = db.query(
        func.date(NewsArticle.created_at).label('date'),
        func.count(NewsArticle.id).label('count')
    ).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date
    ).group_by(func.date(NewsArticle.created_at)).order_by('date').all()
    daily_monitor = db.query(
        func.date(MonitoredPost.created_at).label("date"),
        func.count(MonitoredPost.id).label("count"),
    ).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.created_at >= start_date,
    ).group_by(func.date(MonitoredPost.created_at)).order_by("date").all()

    articles_by_day = _merge_day_counts(daily_news, daily_monitor)

    # Emotion Distribution
    emotion_rows = db.query(
        NewsArticle.emotion_label, func.count(NewsArticle.id)
    ).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date,
        NewsArticle.emotion_label != None,
    ).group_by(NewsArticle.emotion_label).all()

    emotion_distribution: dict[str, int] = {}
    for label, cnt in emotion_rows:
        if label:
            emotion_distribution[label] = cnt

    comment_emotion_rows = db.query(
        Comment.emotion_label, func.count(Comment.id)
    ).join(NewsArticle).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date,
        Comment.created_at >= start_date,
        Comment.emotion_label != None,
    ).group_by(Comment.emotion_label).all()
    for label, cnt in comment_emotion_rows:
        if label:
            emotion_distribution[label] = emotion_distribution.get(label, 0) + cnt
    monitor_emotion_rows = db.query(
        MonitoredPost.emotion_label, func.count(MonitoredPost.id)
    ).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.created_at >= start_date,
        MonitoredPost.emotion_label != None,
    ).group_by(MonitoredPost.emotion_label).all()
    for label, cnt in monitor_emotion_rows:
        if label:
            emotion_distribution[label] = emotion_distribution.get(label, 0) + cnt
    page_comment_emotion_rows = db.query(
        PageComment.emotion_label, func.count(PageComment.id)
    ).join(MonitoredPost).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        PageComment.emotion_label != None,
        MonitoredPost.created_at >= start_date,
    ).group_by(PageComment.emotion_label).all()
    for label, cnt in page_comment_emotion_rows:
        if label:
            emotion_distribution[label] = emotion_distribution.get(label, 0) + cnt

    if not emotion_distribution and combined_total_items > 0:
        emotion_distribution = {
            "anger": round(combined_negative * 0.5),
            "sadness": round(combined_negative * 0.3),
            "fear": round(combined_negative * 0.2),
            "joy": round(combined_positive * 0.8),
            "surprise": round(combined_positive * 0.2),
            "neutral": combined_neutral,
        }

    # Risk Score
    risk_score, risk_level = ml_service.calculate_risk(
        negative_count=combined_negative,
        total_count=max(1, combined_total_items),
        discussion_volume=max(1, combined_total_items),
        topic_growth=1.0,
        hist_avg=max(combined_total_items * 0.8, 10),
    )

    # Alerts — scoped to user via topic_id
    alert_list: list[dict] = []
    try:
        alert_rows = db.query(Alert).join(Topic, Alert.topic_id == Topic.id, isouter=True).filter(
            Alert.is_resolved == False,
            (Alert.user_id == current_user.id) | (Topic.user_id == current_user.id) | (Alert.topic_id == None),
        ).order_by(Alert.created_at.desc()).limit(5).all()
        alert_list = [
            {
                "id": a.id,
                "topic_id": a.topic_id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": a.message,
                "risk_score": a.risk_score,
                "created_at": a.created_at.isoformat() if a.created_at else "",
            }
            for a in alert_rows
        ]
    except Exception:
        pass

    # IMPORTANT:
    # Dashboard endpoint must be read-only to avoid DB lock contention with schedulers.
    # Alert/notification creation should happen in dedicated background pipelines.

    # Trending Keywords
    trending_keywords = _extract_trending_kw(db, current_user.id, start_date, limit=20)

    # Sentiment Timeline
    sentiment_timeline = _build_sentiment_timeline(db, current_user.id, start_date)
    monitor_sentiment_rows = db.query(
        func.date(MonitoredPost.created_at).label("day"),
        MonitoredPost.sentiment,
        func.count(MonitoredPost.id).label("cnt"),
    ).join(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
        MonitoredPost.created_at >= start_date,
    ).group_by(func.date(MonitoredPost.created_at), MonitoredPost.sentiment).order_by("day").all()
    timeline_map: dict[str, dict[str, Any]] = {}
    for row in sentiment_timeline:
        key = row["date"]
        timeline_map[key] = {
            "date": key,
            "positive": int(row.get("positive", 0)),
            "neutral": int(row.get("neutral", 0)),
            "negative": int(row.get("negative", 0)),
            "total": int(row.get("total", 0)),
        }
    for day, sentiment, cnt in monitor_sentiment_rows:
        ds = day.isoformat() if isinstance(day, datetime) else str(day)
        if ds not in timeline_map:
            timeline_map[ds] = {"date": ds, "positive": 0, "neutral": 0, "negative": 0, "total": 0}
        if sentiment in ("positive", "neutral", "negative"):
            timeline_map[ds][sentiment] += int(cnt or 0)
            timeline_map[ds]["total"] += int(cnt or 0)
    sentiment_timeline = [timeline_map[k] for k in sorted(timeline_map.keys())]

    top_monitored_pages = db.query(
        MonitoredPage.id,
        MonitoredPage.name,
        func.count(MonitoredPost.id).label("posts_count"),
    ).outerjoin(MonitoredPost).filter(
        MonitoredPage.user_id == current_user.id,
    ).group_by(MonitoredPage.id, MonitoredPage.name).order_by(
        func.count(MonitoredPost.id).desc()
    ).limit(5).all()
    monitored_overview = {
        "pages_count": int(monitored_pages_count),
        "posts_count": int(monitored_posts_count),
        "comments_count": int(monitored_comments_count),
        "positive_posts": int(monitored_positive_posts),
        "neutral_posts": int(monitored_neutral_posts),
        "negative_posts": int(monitored_negative_posts),
        "top_pages": [
            {"id": int(pid), "name": name, "posts_count": int(posts_count or 0)}
            for pid, name, posts_count in top_monitored_pages
        ],
    }
    negative_ratio = combined_negative / max(1, combined_total_items)
    open_alerts = len(alert_list)
    brand_health_score = int(max(0, min(100, 100 - negative_ratio * 55 - open_alerts * 7 - (risk_score or 0) * 0.25)))
    top_attention = None
    if top_monitored_pages:
        top_attention = top_monitored_pages[0][1]
    elif top_topics:
        top_attention = top_topics[0].get("name")
    exec_summary = executive_summary(
        total_items=combined_total_items,
        negative_count=combined_negative,
        alert_count=open_alerts,
        risk_level=risk_level,
        top_topic=top_attention,
    )
    opportunities: list[str] = []
    if combined_positive > combined_negative and combined_positive > 0:
        opportunities.append("Có nhiều tín hiệu tích cực hơn tiêu cực; nên khai thác phản hồi tốt làm nội dung truyền thông.")
    if trending_keywords:
        opportunities.append(f"Từ khóa đang nổi: {trending_keywords[0]['keyword']} — có thể dùng để theo dõi nhu cầu/chủ đề quan tâm.")
    anomalies: list[str] = []
    if negative_ratio >= 0.3:
        anomalies.append("Tỷ lệ nội dung tiêu cực vượt 30%, cần kiểm tra nguyên nhân chính.")
    if open_alerts:
        anomalies.append(f"Có {open_alerts} cảnh báo đang mở trên hệ thống.")

    return DashboardSummaryOut(
        total_topics=total_topics,
        total_articles=combined_total_items,
        positive_count=combined_positive,
        neutral_count=combined_neutral,
        negative_count=combined_negative,
        positive_percentage=round(positive_percentage, 2),
        neutral_percentage=round(neutral_percentage, 2),
        negative_percentage=round(negative_percentage, 2),
        period_days=days,
        top_topics=top_topics,
        articles_by_day=articles_by_day,
        emotion_distribution=emotion_distribution,
        risk_score=risk_score,
        risk_level=risk_level,
        alerts=alert_list,
        trending_keywords=trending_keywords,
        sentiment_timeline=sentiment_timeline,
        monitored_overview=monitored_overview,
        brand_health_score=brand_health_score,
        executive_summary=exec_summary,
        opportunities=opportunities,
        anomalies=anomalies,
    )


@router.get("/command-center")
async def get_dashboard_command_center(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365),
    source: str = Query("all"),
    risk: str = Query("all"),
    topic_id: int | None = Query(None),
):
    start_date = datetime.utcnow() - timedelta(days=days)
    cache_key = f"cc:{current_user.id}:{days}:{source}:{risk}:{topic_id or 0}"
    now_ts = time.time()
    cached = _DASHBOARD_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) <= _DASHBOARD_TTL_SECONDS:
        return cached[1]

    summary = await get_dashboard_summary(current_user=current_user, db=db, days=days)
    top_topics = summary.top_topics or []
    topic_comment_counts = _topic_comment_counts_map(db, current_user.id, start_date)
    alerts = summary.alerts or []
    timeline = summary.sentiment_timeline or []
    total = int(summary.total_articles or 0)
    negative = int(summary.negative_count or 0)
    neg_ratio = (negative / max(1, total)) * 100.0
    prev_total = int(max(0, total - (timeline[-2]["total"] if len(timeline) >= 2 else 0)))
    delta_pct = ((total - prev_total) / max(1, prev_total)) * 100.0

    source_diversity = len({(x.get("name") or "").strip() for x in top_topics if (x.get("name") or "").strip()})
    coverage = _confidence_and_coverage(total, source_diversity, days)
    overview_kpis = [
        {"key": "total_sources", "label": "Tổng nguồn theo dõi", "value": int(summary.total_topics or 0) + int((summary.monitored_overview or {}).get("pages_count", 0)), "delta_pct": round(delta_pct, 2), "tone": "indigo", "tooltip": "Topic + page monitor đang active."},
        {"key": "hot_alerts", "label": "Cảnh báo nóng", "value": len(alerts), "delta_pct": 0.0, "tone": "rose", "tooltip": "Số cảnh báo đang mở."},
        {"key": "negative_ratio", "label": "Tỷ lệ tiêu cực", "value": round(neg_ratio, 2), "delta_pct": round(delta_pct * 0.4, 2), "tone": "amber", "tooltip": "Negative / tổng volume."},
        {"key": "coverage_24h", "label": "Độ phủ 24h", "value": coverage["coverage_24h_pct"], "delta_pct": round(coverage["coverage_24h_pct"] - 50, 2), "tone": "emerald", "tooltip": "Mức độ thu thập ngắn hạn."},
        {"key": "coverage_7d", "label": "Độ phủ 7d", "value": coverage["coverage_7d_pct"], "delta_pct": round(coverage["coverage_7d_pct"] - 60, 2), "tone": "blue", "tooltip": "Mức độ thu thập trung hạn."},
        {"key": "high_risk_topic", "label": "Chủ đề rủi ro cao", "value": (top_topics[0]["name"] if top_topics else "Không có"), "delta_pct": float(top_topics[0].get("news_count", 0) if top_topics else 0), "tone": "rose", "tooltip": "Chủ đề có volume cao nhất."},
    ]
    risk_radar = [
        {
            "rank": i + 1,
            "severity": a.get("severity", "medium"),
            "title": a.get("message") or a.get("alert_type") or "Cảnh báo",
            "reason": f"Risk score {a.get('risk_score', 0)}",
            "has_comments": bool(topic_comment_counts.get(int(a.get("topic_id")), 0)) if a.get("topic_id") else False,
            "comments_count": int(topic_comment_counts.get(int(a.get("topic_id")), 0)) if a.get("topic_id") else 0,
            "cta_view": "/alerts",
            "cta_open_source": "/alerts",
            "cta_ai_plan": "/reports",
            "cta_ai_plan_query": {
                "topicId": int(a.get("topic_id")) if a.get("topic_id") else None,
                "competitorId": int(top_topics[0]["id"]) if top_topics and (not a.get("topic_id") or int(top_topics[0]["id"]) != int(a.get("topic_id"))) else (int(top_topics[1]["id"]) if len(top_topics) > 1 else None),
                "days": int(days),
                "riskContext": (a.get("severity") or "medium").lower(),
                "riskTitle": (a.get("message") or a.get("alert_type") or "Cảnh báo")[:120],
                "alertId": int(a.get("id")) if a.get("id") else None,
            },
        }
        for i, a in enumerate(alerts[:5])
    ]
    if not risk_radar:
        risk_radar = [
            {
                "rank": i + 1,
                "severity": "high" if i < 2 else "medium",
                "title": t["name"],
                "reason": f"{t.get('news_count', 0)} bài trong kỳ.",
                "has_comments": bool(topic_comment_counts.get(int(t["id"]), 0)),
                "comments_count": int(topic_comment_counts.get(int(t["id"]), 0)),
                "cta_view": f"/topics/{t['id']}/news?topicId={t['id']}",
                "cta_open_source": f"/topics/{t['id']}/news?topicId={t['id']}",
                "cta_ai_plan": "/reports",
                "cta_ai_plan_query": {
                    "topicId": int(t["id"]),
                    "competitorId": int(top_topics[1]["id"]) if len(top_topics) > 1 and int(top_topics[1]["id"]) != int(t["id"]) else None,
                    "days": int(days),
                    "riskContext": "high" if i < 2 else "medium",
                    "riskTitle": f"Tín hiệu tăng ở {t['name']}"[:120],
                    "alertId": None,
                },
            }
            for i, t in enumerate(top_topics[:5])
        ]
    risk_radar = sorted(
        risk_radar,
        key=lambda item: (
            1 if item.get("has_comments") else 0,
            int(item.get("comments_count") or 0),
            _SEVERITY_ORDER.get(str(item.get("severity", "")).lower(), 0),
            -int(item.get("rank") or 999),
        ),
        reverse=True,
    )
    for idx, item in enumerate(risk_radar):
        item["rank"] = idx + 1
        comments_count = int(item.get("comments_count") or 0)
        if comments_count > 0:
            base_reason = (item.get("reason") or "").strip()
            item["reason"] = f"{base_reason} Có {comments_count} bình luận đã thu thập."
    channel_breakdown = [
        {"channel": "news", "volume": int(total), "negative_ratio": round(neg_ratio, 2), "discussion_growth_pct": round(delta_pct, 2)},
        {"channel": "social", "volume": int((summary.monitored_overview or {}).get("posts_count", 0)), "negative_ratio": round((int((summary.monitored_overview or {}).get("negative_posts", 0)) / max(1, int((summary.monitored_overview or {}).get("posts_count", 0)))) * 100, 2), "discussion_growth_pct": round(delta_pct * 0.8, 2)},
        {"channel": "youtube", "volume": 0, "negative_ratio": 0.0, "discussion_growth_pct": 0.0},
    ]
    if source != "all":
        channel_breakdown = [c for c in channel_breakdown if c["channel"] == source]
    ai_brief = _build_ai_brief(
        total_items=total,
        negative_count=negative,
        risk_level=(summary.risk_level or "LOW"),
        open_alerts=len(alerts),
        top_topic_name=(top_topics[0]["name"] if top_topics else ""),
        trend_delta_pct=delta_pct,
    )
    what_changed = [
        f"Volume thay đổi {total - prev_total} ({delta_pct:.1f}%) so với kỳ trước.",
        f"Cảnh báo đang mở: {len(alerts)}.",
        f"Điểm nóng hiện tại: {(top_topics[0]['name'] if top_topics else 'chưa xác định')}.",
    ]
    actions = [
        {"priority": 1, "title": "Ưu tiên xử lý top cảnh báo", "detail": "Mở Risk Radar và xử lý từ mức cao.", "expected_impact": "Giảm rủi ro lan truyền trong 24h."},
        {"priority": 2, "title": "Chuẩn hóa thông điệp phản hồi", "detail": "Soạn FAQ ngắn theo chủ đề tiêu cực.", "expected_impact": "Giảm tranh cãi lặp lại."},
        {"priority": 3, "title": "Duy trì điểm tích cực", "detail": "Đẩy nội dung tích cực từ nguồn ổn định.", "expected_impact": "Giữ niềm tin thương hiệu."},
    ]
    payload = {
        "overview_kpis": overview_kpis,
        "risk_radar": risk_radar,
        "trend_timeseries": timeline,
        "channel_breakdown": channel_breakdown,
        "ai_brief": ai_brief,
        "actions": actions,
        "what_changed": what_changed,
        "data_coverage": coverage,
        "summary": summary.model_dump(),
    }
    _DASHBOARD_CACHE[cache_key] = (now_ts, payload)
    return payload
