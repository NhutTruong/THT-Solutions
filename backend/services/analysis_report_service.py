from __future__ import annotations

import json
from collections import Counter
from datetime import datetime

from sqlalchemy.orm import Session

from backend.models import Topic, NewsArticle, Comment
from backend.utils.text_processing import extract_keywords, normalize_unicode
from backend.utils.topic_rules import match_topic


def _safe_text(title: str | None, content: str | None) -> str:
    return normalize_unicode(content or title or "")


def _percent(count: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((count / total) * 100, 2)


def build_analysis_report(
    db: Session,
    limit_articles: int = 0,
    limit_comments: int = 0,
    top_keywords: int = 20,
    top_negative: int = 5,
    include_classification: bool = False,
    user_id: int | None = None,
) -> tuple[dict, list[dict]]:
    topic_query = db.query(Topic).filter(Topic.is_active == True)
    if user_id is not None:
        topic_query = topic_query.filter(Topic.user_id == user_id)
    topics = topic_query.order_by(Topic.id).all()
    topic_map = {topic.id: topic for topic in topics}
    topic_stats = {
        topic.id: {
            "topic_id": topic.id,
            "topic_name": topic.name,
            "category": topic.category or "",
            "article_count": 0,
            "comment_count": 0,
            "positive_count": 0,
            "neutral_count": 0,
            "negative_count": 0,
        }
        for topic in topics
    }

    article_sentiment = Counter()
    comment_sentiment = Counter()
    source_counts = Counter()
    article_keyword_counts = Counter()
    comment_keyword_counts = Counter()

    article_total = 0
    comment_total = 0
    article_topic_by_id: dict[int, int] = {}

    article_query = db.query(NewsArticle).join(Topic).filter(Topic.is_active == True)
    if user_id is not None:
        article_query = article_query.filter(Topic.user_id == user_id)
    article_query = article_query.order_by(NewsArticle.id.desc())
    if limit_articles:
        article_query = article_query.limit(limit_articles)

    for article in article_query.yield_per(200):
        article_total += 1
        article_topic_by_id[article.id] = article.topic_id
        sentiment = (article.sentiment or "neutral").lower()
        article_sentiment[sentiment] += 1
        source_counts[article.source or "unknown"] += 1

        topic_stat = topic_stats.get(article.topic_id)
        if topic_stat:
            topic_stat["article_count"] += 1
            if sentiment in {"positive", "neutral", "negative"}:
                topic_stat[f"{sentiment}_count"] += 1

        text = _safe_text(article.title, article.content)
        if text:
            for kw in extract_keywords(text, limit=8):
                article_keyword_counts[kw] += 1

    negative_comments: list[dict] = []
    comment_query = db.query(Comment).join(NewsArticle).join(Topic).filter(Topic.is_active == True)
    if user_id is not None:
        comment_query = comment_query.filter(Topic.user_id == user_id)
    comment_query = comment_query.order_by(Comment.id.desc())
    if limit_comments:
        comment_query = comment_query.limit(limit_comments)

    for comment in comment_query.yield_per(200):
        comment_total += 1
        sentiment = (comment.sentiment or "neutral").lower()
        comment_sentiment[sentiment] += 1

        topic_id = article_topic_by_id.get(comment.news_article_id)
        topic_stat = topic_stats.get(topic_id)
        if topic_stat:
            topic_stat["comment_count"] += 1

        text = normalize_unicode(comment.comment_text or "")
        if text:
            for kw in extract_keywords(text, limit=8):
                comment_keyword_counts[kw] += 1

        if sentiment == "negative":
            negative_comments.append(
                {
                    "comment_id": comment.id,
                    "article_id": comment.news_article_id,
                    "source": comment.source,
                    "username": getattr(comment, 'username', None),
                    "sentiment_score": float(comment.sentiment_score or 0.0),
                    "like_count": int(comment.like_count or 0),
                    "text": text[:280],
                }
            )

    negative_comments.sort(
        key=lambda item: (item["sentiment_score"], item["like_count"]),
        reverse=True,
    )
    negative_comments = negative_comments[:top_negative]

    for stat in topic_stats.values():
        total = stat["article_count"]
        stat["negative_ratio"] = _percent(stat["negative_count"], total)

    report = {
        "generated_at": datetime.utcnow().isoformat(),
        "totals": {
            "topics": len(topics),
            "articles": article_total,
            "comments": comment_total,
        },
        "article_sentiment": {
            "counts": dict(article_sentiment),
            "percentages": {
                "positive": _percent(article_sentiment["positive"], article_total),
                "neutral": _percent(article_sentiment["neutral"], article_total),
                "negative": _percent(article_sentiment["negative"], article_total),
            },
        },
        "comment_sentiment": {
            "counts": dict(comment_sentiment),
            "percentages": {
                "positive": _percent(comment_sentiment["positive"], comment_total),
                "neutral": _percent(comment_sentiment["neutral"], comment_total),
                "negative": _percent(comment_sentiment["negative"], comment_total),
            },
        },
        "top_sources": [
            {"source": source, "count": count}
            for source, count in source_counts.most_common(10)
        ],
        "top_keywords_articles": [
            {"keyword": keyword, "count": count}
            for keyword, count in article_keyword_counts.most_common(top_keywords)
        ],
        "top_keywords_comments": [
            {"keyword": keyword, "count": count}
            for keyword, count in comment_keyword_counts.most_common(top_keywords)
        ],
        "top_negative_comments": negative_comments,
        "topic_stats": list(topic_stats.values()),
    }

    classification_rows: list[dict] = []
    if include_classification and topics:
        classification_query = db.query(NewsArticle).join(Topic).filter(Topic.is_active == True)
        if user_id is not None:
            classification_query = classification_query.filter(Topic.user_id == user_id)
        for article in classification_query.order_by(NewsArticle.id.desc()).yield_per(200):
            text = _safe_text(article.title, article.content)
            matched: list[tuple[Topic, list[str]]] = []
            for topic in topics:
                related = json.loads(topic.related_keywords) if topic.related_keywords else []
                exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
                ok, matched_keywords = match_topic(
                    text=text,
                    main_keyword=topic.main_keyword,
                    related_keywords=related,
                    exclude_keywords=exclude,
                )
                if ok:
                    matched.append((topic, matched_keywords))

            matched_ids = "|".join(str(t.id) for t, _ in matched)
            matched_names = "|".join(t.name for t, _ in matched)
            matched_keywords = {
                str(t.id): keywords for t, keywords in matched if keywords
            }
            classification_rows.append(
                {
                    "article_id": article.id,
                    "source_url": article.source_url,
                    "title": article.title,
                    "assigned_topic_id": article.topic_id,
                    "assigned_topic_name": topic_map.get(article.topic_id).name
                    if topic_map.get(article.topic_id)
                    else "",
                    "matched_topic_ids": matched_ids,
                    "matched_topic_names": matched_names,
                    "matched_keywords": json.dumps(matched_keywords, ensure_ascii=False),
                    "match_count": len(matched),
                }
            )

    return report, classification_rows
