from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from backend.models import Comment, NewsArticle, Topic
from backend.utils.text_processing import normalize_unicode


ASPECT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gia_ca": ("gia", "đắt", "re", "khuyen mai", "phi", "cao"),
    "chat_luong": ("lỗi", "hỏng", "kém", "chat luong", "khong ben", "không tốt"),
    "giao_hang": ("giao", "ship", "tre", "cham", "trễ", "van chuyen"),
    "cham_soc_khach_hang": ("hotline", "tu van", "nhan vien", "ho tro", "support", "cham soc"),
    "trai_nghiem_nen_tang": ("app", "website", "dang nhap", "thanh toan", "lag", "loi he thong"),
}

ASPECT_LABELS = {
    "gia_ca": "Giá cả",
    "chat_luong": "Chất lượng sản phẩm",
    "giao_hang": "Giao hàng",
    "cham_soc_khach_hang": "Chăm sóc khách hàng",
    "trai_nghiem_nen_tang": "Trải nghiệm nền tảng",
}


def _calculate_topic_window_stats(db: Session, topic_id: int, start_date: datetime) -> dict[str, Any]:
    article_rows = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= start_date,
    ).all()

    comment_rows = db.query(Comment).join(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        Comment.created_at >= start_date,
    ).all()

    sentiment_counter = Counter()
    for article in article_rows:
        sentiment_counter[(article.sentiment or "neutral").lower()] += 1
    for comment in comment_rows:
        sentiment_counter[(comment.sentiment or "neutral").lower()] += 1

    total_mentions = len(article_rows) + len(comment_rows)
    negative_count = sentiment_counter["negative"]
    positive_count = sentiment_counter["positive"]
    neutral_count = sentiment_counter["neutral"]

    if total_mentions <= 0:
        return {
            "mentions": 0,
            "negative_count": 0,
            "positive_count": 0,
            "neutral_count": 0,
            "negative_ratio": 0.0,
            "positive_ratio": 0.0,
            "neutral_ratio": 0.0,
        }

    return {
        "mentions": total_mentions,
        "negative_count": negative_count,
        "positive_count": positive_count,
        "neutral_count": neutral_count,
        "negative_ratio": round((negative_count / total_mentions) * 100, 2),
        "positive_ratio": round((positive_count / total_mentions) * 100, 2),
        "neutral_ratio": round((neutral_count / total_mentions) * 100, 2),
    }


def _extract_pain_points(db: Session, topic_id: int, start_date: datetime, top_k: int) -> list[dict[str, Any]]:
    negative_comments = db.query(Comment).join(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        Comment.created_at >= start_date,
        Comment.sentiment == "negative",
    ).order_by(Comment.id.desc()).all()

    if not negative_comments:
        return []

    aspect_counts = Counter()
    aspect_samples: dict[str, str] = {}
    unmatched_count = 0

    for comment in negative_comments:
        text = normalize_unicode(comment.comment_text or "").lower()
        if not text:
            continue

        matched_aspects = [
            aspect
            for aspect, keywords in ASPECT_KEYWORDS.items()
            if any(keyword in text for keyword in keywords)
        ]
        if not matched_aspects:
            unmatched_count += 1
            continue

        for aspect in matched_aspects:
            aspect_counts[aspect] += 1
            if aspect not in aspect_samples:
                aspect_samples[aspect] = (comment.comment_text or "")[:180]

    if unmatched_count:
        aspect_counts["khac"] += unmatched_count
        aspect_samples["khac"] = "Các bình luận tiêu cực không thuộc nhóm cụ thể."

    total_matches = sum(aspect_counts.values()) or 1
    top_aspects = aspect_counts.most_common(top_k)

    result = []
    for aspect, count in top_aspects:
        result.append(
            {
                "aspect_key": aspect,
                "aspect_label": ASPECT_LABELS.get(aspect, "Khác"),
                "count": count,
                "share": round((count / total_matches) * 100, 2),
                "sample_comment": aspect_samples.get(aspect, ""),
            }
        )
    return result


def build_business_insights(
    db: Session,
    user_id: int,
    primary_topic_id: int,
    competitor_topic_id: int,
    days: int = 30,
    top_pain_points: int = 5,
) -> dict[str, Any]:
    start_date = datetime.utcnow() - timedelta(days=days)

    primary_topic = db.query(Topic).filter(
        Topic.id == primary_topic_id,
        Topic.user_id == user_id,
        Topic.is_active == True,
    ).first()
    competitor_topic = db.query(Topic).filter(
        Topic.id == competitor_topic_id,
        Topic.user_id == user_id,
        Topic.is_active == True,
    ).first()

    if not primary_topic or not competitor_topic:
        return {"error": "Topic not found or inactive"}

    primary_stats = _calculate_topic_window_stats(db, primary_topic.id, start_date)
    competitor_stats = _calculate_topic_window_stats(db, competitor_topic.id, start_date)

    total_mentions = primary_stats["mentions"] + competitor_stats["mentions"]
    primary_share = round((primary_stats["mentions"] / total_mentions) * 100, 2) if total_mentions else 0.0
    competitor_share = round((competitor_stats["mentions"] / total_mentions) * 100, 2) if total_mentions else 0.0

    pain_points = _extract_pain_points(
        db=db,
        topic_id=primary_topic.id,
        start_date=start_date,
        top_k=top_pain_points,
    )

    recommendations: list[str] = []
    if primary_stats["negative_ratio"] > competitor_stats["negative_ratio"]:
        recommendations.append(
            f"Ưu tiên xử lý phản hồi tiêu cực của {primary_topic.name} vì tỷ lệ tiêu cực cao hơn đối thủ."
        )
    else:
        recommendations.append(
            f"{primary_topic.name} đang có tỷ lệ tiêu cực tốt hơn {competitor_topic.name}; tận dụng để truyền thông tích cực."
        )

    if pain_points:
        top_pain = pain_points[0]
        recommendations.append(
            f"Tập trung cải thiện nhóm '{top_pain['aspect_label']}' vì chiếm {top_pain['share']}% phản hồi tiêu cực."
        )
    if primary_share < competitor_share:
        recommendations.append(
            f"Tăng Share of Voice cho {primary_topic.name} bằng nội dung chủ động và chiến dịch phản hồi nhanh."
        )

    return {
        "generated_at": datetime.utcnow().isoformat(),
        "window_days": days,
        "primary_topic": {"id": primary_topic.id, "name": primary_topic.name},
        "competitor_topic": {"id": competitor_topic.id, "name": competitor_topic.name},
        "sov": {
            "total_mentions": total_mentions,
            "primary_mentions": primary_stats["mentions"],
            "competitor_mentions": competitor_stats["mentions"],
            "primary_share": primary_share,
            "competitor_share": competitor_share,
            "winner_topic_id": primary_topic.id if primary_share >= competitor_share else competitor_topic.id,
        },
        "sentiment_benchmark": [
            {"topic_id": primary_topic.id, "topic_name": primary_topic.name, **primary_stats},
            {"topic_id": competitor_topic.id, "topic_name": competitor_topic.name, **competitor_stats},
        ],
        "pain_points": pain_points,
        "action_recommendations": recommendations,
    }
