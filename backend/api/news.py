"""
News articles API endpoints
"""
import json
import logging
from urllib.parse import urlparse
from collections import Counter, defaultdict
import math

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List, Any
from datetime import datetime, timedelta
import csv
import io
import re
from fastapi.responses import StreamingResponse
from uuid import uuid4
import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

from backend.database import get_db
from backend.models import User, Topic, NewsArticle, Comment
from backend.schemas import (
    CommentOut,
    NewsArticleDetailOut,
    NewsArticleOut,
    NewsArticleUpdate,
    NewsArticleCreate,
    ArticleQueryOut,
)
from backend.auth import get_current_active_user
from backend.utils.ai_service import analyze_sentiment_async
from backend.services.ai_insight_service import score_content_risk, suggested_actions_for_risk
from backend.services.llm_service import generate_ai_summary, generate_trend_insight, generate_news_article_insight_pack
from backend.utils.news_article_flow import extract_article_flow_from_html

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/news", tags=["News"])

_READER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)

_VI_STOPWORDS = {
    "va", "và", "la", "là", "cua", "của", "cho", "voi", "với", "trong", "tren", "trên",
    "mot", "một", "nhung", "những", "duoc", "được", "dang", "đang", "theo", "khi", "tai",
    "tu", "từ", "den", "đến", "nay", "nay", "sau", "ve", "về", "co", "có", "khong", "không",
    "se", "sẽ", "da", "đã", "cac", "các", "noi", "nói", "thi", "thì", "chi", "chỉ",
}

_SYNONYM_MAP = {
    "gia dien": "giá điện",
    "gia xang": "giá xăng",
    "nang luong": "năng lượng",
    "hoa don dien": "hóa đơn điện",
    "dien luc": "điện lực",
}

_SOURCE_WEIGHT = {
    "vnexpress": 1.0,
    "tuoitre": 1.0,
    "dantri": 0.95,
    "thanhnien": 0.95,
    "vietnamnet": 0.9,
    "cafef": 0.85,
}


def _normalize_token(token: str) -> str:
    t = re.sub(r"\s+", " ", (token or "").strip().lower())
    t = re.sub(r"[^0-9a-zA-ZÀ-ỹ\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return ""
    return _SYNONYM_MAP.get(t, t)


def _extract_keywords(text: str) -> list[str]:
    text = (text or "").lower()
    text = re.sub(r"https?://\S+", " ", text)
    tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ]{3,}", text)
    out: list[str] = []
    for tk in tokens:
        n = _normalize_token(tk)
        if not n or n in _VI_STOPWORDS:
            continue
        out.append(n)
    return out


def _keyword_weight(source: str, spread: int) -> float:
    s = (source or "").lower()
    base = 0.8
    for k, v in _SOURCE_WEIGHT.items():
        if k in s:
            base = v
            break
    return base * (1.0 + min(0.6, spread * 0.08))


def _confidence_payload(sample_size: int, source_diversity: int, ai_used: bool) -> dict[str, Any]:
    vol = min(1.0, sample_size / 60.0)
    div = min(1.0, source_diversity / 8.0)
    ai_bonus = 0.08 if ai_used else 0.0
    score = max(0.05, min(0.98, 0.55 * vol + 0.35 * div + ai_bonus))
    if score >= 0.75:
        level = "high"
    elif score >= 0.45:
        level = "medium"
    else:
        level = "low"
    return {
        "level": level,
        "score": round(score, 3),
        "sample_size": int(sample_size),
        "source_diversity": int(source_diversity),
        "note": f"Tin cậy {level}: {sample_size} mẫu, {source_diversity} nguồn.",
    }


def _keyword_insight_pack(current_articles: list[NewsArticle], previous_articles: list[NewsArticle], topic: Topic) -> dict[str, Any]:
    topic_text = f"{topic.main_keyword} {' '.join(json.loads(topic.related_keywords) if topic.related_keywords else [])}".lower()
    current_counter: Counter[str] = Counter()
    previous_counter: Counter[str] = Counter()
    sentiment_split: dict[str, dict[str, int]] = defaultdict(lambda: {"positive": 0, "neutral": 0, "negative": 0})
    per_keyword_sources: dict[str, set[str]] = defaultdict(set)

    def ingest(rows: list[NewsArticle], counter: Counter[str], with_sentiment: bool = False):
        for row in rows:
            kw = _extract_keywords(f"{row.title or ''} {row.summary or ''} {row.content or ''}")
            for token in kw:
                if token in _VI_STOPWORDS:
                    continue
                if token not in topic_text and len(token) < 5:
                    continue
                counter[token] += 1
                per_keyword_sources[token].add((row.source or "").lower())
                if with_sentiment:
                    sentiment = (row.sentiment or "neutral").lower()
                    if sentiment not in ("positive", "neutral", "negative"):
                        sentiment = "neutral"
                    sentiment_split[token][sentiment] += 1

    ingest(current_articles, current_counter, with_sentiment=True)
    ingest(previous_articles, previous_counter, with_sentiment=False)

    scored_current: list[tuple[str, float]] = []
    rising: list[dict[str, Any]] = []
    falling: list[dict[str, Any]] = []
    for token, cnt in current_counter.items():
        prev = previous_counter.get(token, 0)
        spread = len(per_keyword_sources.get(token, set()))
        weight = _keyword_weight(next(iter(per_keyword_sources.get(token, {""}))), spread)
        scored_current.append((token, cnt * weight))
        rise_score = (cnt - prev) / max(1.0, math.sqrt(prev + 1))
        payload = {"keyword": token, "current": cnt, "previous": prev, "rising_score": round(rise_score, 3)}
        if rise_score >= 0.8:
            rising.append(payload)
        elif prev > cnt and (prev - cnt) >= 2:
            falling.append(payload)

    top_keywords_current = [
        {"keyword": k, "score": round(float(s), 3), "count": int(current_counter.get(k, 0))}
        for k, s in sorted(scored_current, key=lambda x: x[1], reverse=True)[:12]
    ]

    keyword_action_hint = [
        {
            "keyword": item["keyword"],
            "hint": (
                "Ưu tiên FAQ và thông điệp giải thích rõ nguyên nhân/giải pháp."
                if sentiment_split[item["keyword"]]["negative"] > sentiment_split[item["keyword"]]["positive"]
                else "Có thể khuếch đại nội dung tích cực và case thực tế."
            ),
        }
        for item in top_keywords_current[:6]
    ]

    entity_candidates = Counter()
    for a in current_articles:
        for ent in re.findall(r"\b[A-ZÀ-Ỹ][A-Za-zÀ-ỹ0-9]{2,}\b", f"{a.title or ''} {a.summary or ''}"):
            entity_candidates[ent] += 1

    return {
        "top_keywords_current": top_keywords_current,
        "rising_keywords": sorted(rising, key=lambda x: x["rising_score"], reverse=True)[:8],
        "falling_keywords": sorted(falling, key=lambda x: (x["previous"] - x["current"]), reverse=True)[:8],
        "keyword_sentiment_split": {k: v for k, v in list(sentiment_split.items())[:20]},
        "keyword_action_hint": keyword_action_hint,
        "entities": [{"entity": k, "count": v} for k, v in entity_candidates.most_common(10)],
    }


def _topic_clusters(articles: list[NewsArticle]) -> list[dict[str, Any]]:
    by_source: dict[str, list[NewsArticle]] = defaultdict(list)
    for a in articles:
        by_source[(a.source or "unknown").lower()].append(a)
    total = max(1, len(articles))
    clusters: list[dict[str, Any]] = []
    for source, rows in sorted(by_source.items(), key=lambda x: len(x[1]), reverse=True)[:5]:
        neg = sum(1 for r in rows if (r.sentiment or "").lower() == "negative")
        pos = sum(1 for r in rows if (r.sentiment or "").lower() == "positive")
        clusters.append(
            {
                "name": f"Cụm nguồn {source}",
                "share": round(len(rows) / total, 3),
                "sentiment": {
                    "positive": pos,
                    "negative": neg,
                    "neutral": max(0, len(rows) - pos - neg),
                },
            }
        )
    return clusters


def _rule_based_brief(topic: Topic, overview: dict[str, Any], top_source: str, keyword_pack: dict[str, Any]) -> list[str]:
    neg_ratio = float(overview.get("negative_ratio", 0.0))
    trend = float(overview.get("trend_7d_delta_pct", 0.0))
    rising = keyword_pack.get("rising_keywords") or []
    top_rising = rising[0]["keyword"] if rising else "chưa rõ"
    s1 = f"Chủ đề {topic.name} hiện ghi nhận {overview.get('total_articles', 0)} bài và {overview.get('total_comments', 0)} bình luận trong kỳ theo dõi."
    s2 = f"Tín hiệu dư luận {'nghiêng tiêu cực' if neg_ratio >= 35 else 'khá cân bằng'} với tỷ lệ tiêu cực {neg_ratio:.1f}%."
    s3 = f"Biến động 7 ngày {'tăng' if trend >= 0 else 'giảm'} {abs(trend):.1f}% so với kỳ trước, tập trung ở nguồn {top_source or 'không xác định'}."
    s4 = f"Từ khóa thay đổi nổi bật là '{top_rising}', cho thấy mối quan tâm đang dịch chuyển theo hướng mới."
    s5 = "Khuyến nghị: ưu tiên phản hồi nhóm vấn đề tiêu cực trước, sau đó mở rộng nội dung giải thích dựa trên bằng chứng từ nguồn chính."
    return [s1, s2, s3, s4, s5]


def _should_fetch_article_flow(source_url: str, source: str) -> bool:
    u = (source_url or "").strip()
    if not u.startswith("http"):
        return False
    low = u.lower()
    for bad in (
        "facebook.com",
        "fb.com",
        "youtube.com",
        "youtu.be",
        "tiktok.com",
        "instagram.com",
        "twitter.com",
        "x.com",
    ):
        if bad in low:
            return False
    try:
        host = (urlparse(u).hostname or "").lower()
    except Exception:
        return False
    if any(
        x in host
        for x in (
            "vnexpress",
            "dantri",
            "tuoitre",
            "thanhnien",
            "vietnamnet",
            "zing",
            "vtc",
            "laodong",
            "cafef",
            "nld",
            "suckhoedoisong",
        )
    ):
        return True
    s = (source or "").lower()
    if s in ("vnexpress", "dantri", "tuoitre", "thanhnien", "news"):
        return True
    return host.endswith(".vn") or host.endswith(".com.vn")


def _load_article_flow_from_url(url: str) -> list[dict[str, Any]]:
    try:
        r = requests.get(
            url,
            timeout=10,
            headers={
                "User-Agent": _READER_UA,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            },
        )
        if r.status_code != 200 or not (r.text or "").strip():
            return []
        if len(r.text) < 500:
            return []
        return extract_article_flow_from_html(r.text, url)
    except Exception as e:
        logger.debug("article_flow fetch failed for %s: %s", url, e)
        return []


def _article_key_points(title: str, content: str, limit: int = 5) -> list[str]:
    text = re.sub(r"\s+", " ", (content or "").strip())
    parts = [p.strip(" -•") for p in re.split(r"(?<=[.!?])\s+", text) if len(p.strip()) >= 45]
    if not parts and title:
        parts = [title.strip()]
    return parts[:limit]


def _article_implication(sentiment: str, negative_ratio: float, source: str) -> str:
    if (sentiment or "").lower() == "negative" or negative_ratio >= 30:
        return f"Bài từ {source or 'nguồn báo'} có thể làm tăng nghi ngại hoặc thảo luận tiêu cực; nên theo dõi phản ứng và chuẩn bị thông tin xác minh."
    if (sentiment or "").lower() == "positive":
        return "Bài này là tín hiệu tích cực, có thể dùng làm tư liệu củng cố hình ảnh hoặc báo cáo truyền thông."
    return "Bài hiện mang sắc thái trung lập; nên theo dõi thêm bình luận và các bài cùng chủ đề trước khi kết luận."


@router.get("/articles", response_model=List[ArticleQueryOut])
async def list_articles(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    topic_id: Optional[int] = Query(None),
    sentiment: Optional[str] = Query(None),
    time_range: Optional[str] = Query(None, description="vd: 7d, 30d"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = db.query(NewsArticle).join(Topic).filter(Topic.user_id == current_user.id)
    if topic_id:
        query = query.filter(NewsArticle.topic_id == topic_id)
    if sentiment:
        query = query.filter(NewsArticle.sentiment == sentiment)
    if time_range:
        days = 30
        if time_range.strip().lower().endswith("d"):
            raw = time_range.strip().lower().replace("d", "")
            if raw.isdigit():
                days = int(raw)
        start_date = datetime.utcnow() - timedelta(days=days)
        query = query.filter(NewsArticle.created_at >= start_date)

    rows = query.order_by(NewsArticle.created_at.desc()).offset(offset).limit(limit).all()
    results: List[ArticleQueryOut] = []
    for row in rows:
        results.append(ArticleQueryOut(
            id=row.id,
            topic_id=row.topic_id,
            topic_name=row.topic.name if row.topic else None,
            title=row.title,
            summary=row.summary,
            source=row.source,
            source_url=row.source_url,
            published_date=row.published_date,
            sentiment=row.sentiment,
            sentiment_score=row.sentiment_score,
            created_at=row.created_at,
        ))
    return results


@router.get("/topics/{topic_id}", response_model=List[NewsArticleOut])
async def list_news(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    sentiment: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    is_spam: Optional[bool] = Query(None),
    is_saved: Optional[bool] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0)
):
    """Lấy danh sách tin bài của chủ đề"""
    # Check access
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
    
    query = db.query(NewsArticle).filter(NewsArticle.topic_id == topic_id)
    
    if sentiment:
        query = query.filter(NewsArticle.sentiment == sentiment)
    if source:
        query = query.filter(NewsArticle.source == source)
    if is_spam is not None:
        query = query.filter(NewsArticle.is_spam == is_spam)
    if is_saved is not None:
        query = query.filter(NewsArticle.is_saved == is_saved)
    
    articles = query.order_by(
        NewsArticle.published_date.desc(),
        NewsArticle.created_at.desc()
    ).offset(offset).limit(limit).all()
    
    return [NewsArticleOut.model_validate(article) for article in articles]


@router.get("/topics/{topic_id}/insights")
async def get_topic_news_insights(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365),
    hours: int = Query(24, ge=1, le=168),
):
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id,
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    now = datetime.utcnow()
    window_hours = max(24, int(days * 24), int(hours))
    cur_start = now - timedelta(hours=window_hours)
    prev_start = cur_start - timedelta(hours=window_hours)

    current_articles = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= cur_start,
    ).order_by(NewsArticle.created_at.desc()).all()
    previous_articles = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at >= prev_start,
        NewsArticle.created_at < cur_start,
    ).all()

    article_ids = [a.id for a in current_articles]
    comments_total = 0
    if article_ids:
        comments_total = int(db.query(func.count(Comment.id)).filter(Comment.news_article_id.in_(article_ids)).scalar() or 0)

    pos = sum(1 for a in current_articles if (a.sentiment or "").lower() == "positive")
    neg = sum(1 for a in current_articles if (a.sentiment or "").lower() == "negative")
    neu = max(0, len(current_articles) - pos - neg)
    neg_ratio = (neg / max(1, len(current_articles))) * 100.0
    prev_total = len(previous_articles)
    trend_7d_delta_pct = ((len(current_articles) - prev_total) / max(1, prev_total)) * 100.0

    source_counter = Counter((a.source or "unknown") for a in current_articles)
    top_source = source_counter.most_common(1)[0][0] if source_counter else "unknown"
    risk_level = "high" if neg_ratio >= 45 else "medium" if neg_ratio >= 25 else "low"

    keyword_pack = _keyword_insight_pack(current_articles, previous_articles, topic)
    clusters = _topic_clusters(current_articles)

    evidence = []
    for a in current_articles[:12]:
        c_count = int(db.query(func.count(Comment.id)).filter(Comment.news_article_id == a.id).scalar() or 0)
        contribution = round((1.5 if (a.sentiment or "").lower() == "negative" else 1.0) * (1 + min(2.0, c_count / 10)), 3)
        evidence.append(
            {
                "article_id": a.id,
                "title": a.title,
                "source": a.source,
                "source_url": a.source_url,
                "sentiment": a.sentiment,
                "published_date": a.published_date.isoformat() if a.published_date else None,
                "comment_count": c_count,
                "contribution_score": contribution,
            }
        )
    evidence.sort(key=lambda x: x["contribution_score"], reverse=True)

    overview = {
        "total_articles": len(current_articles),
        "total_comments": comments_total,
        "sentiment_ratio": {
            "positive": round((pos / max(1, len(current_articles))) * 100, 2),
            "neutral": round((neu / max(1, len(current_articles))) * 100, 2),
            "negative": round((neg / max(1, len(current_articles))) * 100, 2),
        },
        "negative_ratio": round(neg_ratio, 2),
        "risk_level": risk_level,
        "trend_7d_delta_pct": round(trend_7d_delta_pct, 2),
        "quick_conclusion": (
            f"Dư luận đang {'nghiêng tiêu cực' if neg_ratio >= 35 else 'tương đối cân bằng'} "
            f"do nhóm từ khóa {((keyword_pack.get('rising_keywords') or [{}])[0].get('keyword') or 'chưa rõ')}, "
            f"tập trung ở nguồn {top_source}."
        ),
    }
    trend_delta = {
        "current_window_articles": len(current_articles),
        "previous_window_articles": prev_total,
        "delta_articles": len(current_articles) - prev_total,
        "delta_percent": round(trend_7d_delta_pct, 2),
    }

    rule_brief = _rule_based_brief(topic, overview, top_source, keyword_pack)
    llm_text = generate_trend_insight("\n".join((a.summary or a.title or "") for a in current_articles[:20]))
    ai_used = bool(llm_text)
    confidence = _confidence_payload(len(current_articles), len(source_counter), ai_used=ai_used)

    rec_actions = [
        {
            "priority": 1,
            "action": "Khoanh vùng 3 nguồn đóng góp tín hiệu tiêu cực cao nhất và chuẩn bị phản hồi thống nhất.",
            "reason": "Giảm rủi ro lan truyền chéo giữa các nguồn.",
            "expected_impact": "Giảm phản ứng tiêu cực trong 24-48h.",
        },
        {
            "priority": 2,
            "action": "Xuất bản nội dung giải thích tập trung vào từ khóa tăng mạnh.",
            "reason": "Đúng nhu cầu thông tin hiện tại của người đọc.",
            "expected_impact": "Tăng tỷ lệ thảo luận trung lập/tích cực.",
        },
        {
            "priority": 3,
            "action": "Theo dõi thêm nguồn có độ phủ cao nhưng chưa có trong danh sách top hiện tại.",
            "reason": "Tránh bỏ sót tín hiệu sớm.",
            "expected_impact": "Tăng độ tin cậy phát hiện xu hướng.",
        },
    ]

    what_changed = [
        f"Số lượng bài thay đổi {trend_delta['delta_articles']} bài ({trend_delta['delta_percent']}%).",
        f"Tỷ lệ tiêu cực hiện tại {overview['negative_ratio']}%.",
        f"Nguồn đóng góp nổi bật: {top_source}.",
    ]

    return {
        "topic_id": topic_id,
        "topic_name": topic.name,
        "window": {"days": days, "hours": hours},
        "topic_overview": overview,
        "trend_delta": trend_delta,
        "keyword_insight_pack": {
            **keyword_pack,
            "clusters": clusters,
            "pain_points": [x["keyword"] for x in (keyword_pack.get("rising_keywords") or [])[:5]],
            "positive_signals": [x["keyword"] for x in (keyword_pack.get("top_keywords_current") or [])[:5]],
        },
        "recommended_actions": rec_actions[:5],
        "confidence": confidence,
        "ai_brief": {
            "source": "llm" if ai_used else "rule_based",
            "lines": rule_brief if not llm_text else [*rule_brief[:4], llm_text[:320]],
        },
        "what_changed": what_changed,
        "suggested_responses": {
            "news_topic": "Thông điệp ngắn, kiểm chứng nguồn và nêu dữ kiện chính thức.",
            "social_sentiment": "Phản hồi theo FAQ và ưu tiên nhóm bình luận tiêu cực có tương tác cao.",
            "youtube_comments": "Nếu có dữ liệu, chốt 3 câu trả lời mẫu cho câu hỏi lặp lại nhiều nhất.",
        },
        "evidence": evidence[:10],
    }


@router.post("/topics/{topic_id}", response_model=NewsArticleOut, status_code=201)
async def create_news(
    topic_id: int,
    payload: NewsArticleCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """Tạo tin bài mới gắn với chủ đề, tự động phân tích sentiment nếu chưa có"""
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    exists = db.query(NewsArticle).filter(NewsArticle.source_url == payload.source_url).first()
    if exists:
        return NewsArticleOut.model_validate(exists)

    sentiment = payload.sentiment
    sentiment_score = payload.sentiment_score
    if not sentiment:
        result = await analyze_sentiment_async(payload.content or payload.title, model_key=model)
        sentiment = result.get("label", "neutral")
        sentiment_score = result.get("score", 0.5)

    source_url = payload.source_url or f"manual://{uuid4()}"

    article = NewsArticle(
        topic_id=topic.id,
        title=payload.title,
        content=payload.content,
        summary=payload.summary,
        source=payload.source or "user_input",
        source_url=source_url,
        author=payload.author,
        published_date=payload.published_date,
        sentiment=sentiment,
        sentiment_score=sentiment_score,
    )
    db.add(article)
    db.commit()
    db.refresh(article)
    return NewsArticleOut.model_validate(article)


@router.get("/sources")
async def list_sources(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Danh sách nguồn tin và số lượng"""
    rows = db.query(
        NewsArticle.source,
        func.count(NewsArticle.id).label("count")
    ).join(Topic).filter(Topic.user_id == current_user.id).group_by(NewsArticle.source).all()
    return [{"source": s, "count": c} for s, c in rows]


@router.get("/{article_id}/detail", response_model=NewsArticleDetailOut)
async def get_news_article_detail(
    article_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    comment_limit: int = Query(120, ge=10, le=300),
    with_article_flow: bool = Query(True, description="Tải HTML gốc và trích luồng đọc (ảnh/đoạn) giống phân tích URL"),
):
    """Lấy chi tiết tin bài kèm bình luận đã crawl."""
    article = db.query(NewsArticle).join(Topic).filter(
        NewsArticle.id == article_id,
        Topic.user_id == current_user.id,
    ).first()

    if not article:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin bài")

    article.view_count += 1

    comments = db.query(Comment).filter(
        Comment.news_article_id == article.id,
    ).order_by(
        Comment.created_at.desc(),
        Comment.id.desc(),
    ).limit(comment_limit).all()

    all_comment_rows = db.query(Comment.sentiment, func.count(Comment.id)).filter(
        Comment.news_article_id == article.id,
    ).group_by(Comment.sentiment).all()
    counts = {sentiment or "neutral": int(count) for sentiment, count in all_comment_rows}
    total = sum(counts.values())
    positive = counts.get("positive", 0)
    neutral = counts.get("neutral", 0)
    negative = counts.get("negative", 0)

    featured_comments = sorted(
        comments,
        key=lambda c: (int(c.like_count or 0) + 2 * int(c.reply_count or 0), c.id or 0),
        reverse=True,
    )[:5]

    body_text = article.content or article.summary or article.title or ""
    comment_text = "\n".join((c.comment_text or "") for c in comments[:40])
    negative_ratio = (negative / max(1, total)) * 100 if total else 0
    risk = score_content_risk(
        sentiment=article.sentiment,
        negative_ratio=negative_ratio / 100,
        comment_count=total,
        text=f"{article.title}\n{body_text}\n{comment_text[:2000]}",
    )
    actions = suggested_actions_for_risk(risk["level"], negative_ratio / 100)
    llm_summary = generate_ai_summary(article.title or "", body_text)
    llm_implication = generate_trend_insight(comment_text) if len(comment_text.strip()) >= 80 else None
    key_points = _article_key_points(article.title or "", body_text)
    related_rows = db.query(NewsArticle).filter(
        NewsArticle.topic_id == article.topic_id,
        NewsArticle.id != article.id,
    ).order_by(
        NewsArticle.published_date.desc(),
        NewsArticle.created_at.desc(),
    ).limit(6).all()

    impl_text = llm_implication or _article_implication(article.sentiment, negative_ratio, article.source)
    insight_pack = generate_news_article_insight_pack(
        article_id=article.id,
        title=article.title or "",
        body=body_text,
        sentiment=article.sentiment or "neutral",
        media_risk=risk,
        key_points=key_points,
        implication=impl_text,
        recommended_actions=actions,
        related_sources=[(r.source or "") for r in related_rows if r and r.source],
        comments_for_prompt=[(c.comment_text or "") for c in comments[:30]],
    )

    raw_url = (article.source_url or "").split("#reputa-topic-", 1)[0].strip()
    article_flow: list[dict[str, Any]] = []
    if with_article_flow and raw_url and _should_fetch_article_flow(raw_url, article.source or ""):
        article_flow = _load_article_flow_from_url(raw_url)

    db.commit()
    db.refresh(article)

    return NewsArticleDetailOut(
        article=NewsArticleOut.model_validate(article),
        topic_name=article.topic.name if article.topic else None,
        comments=[
            CommentOut(
                news_article_id=c.news_article_id,
                source=c.source,
                article_url=c.article_url,
                comment_text=c.comment_text,
                username=c.username,
                like_count=c.like_count or 0,
                reply_count=c.reply_count or 0,
                created_at=c.created_at,
                sentiment=c.sentiment or "neutral",
                sentiment_score=c.sentiment_score or 0.0,
                emotion_label=c.emotion_label,
            )
            for c in comments
        ],
        featured_comments=[
            CommentOut(
                news_article_id=c.news_article_id,
                source=c.source,
                article_url=c.article_url,
                comment_text=c.comment_text,
                username=c.username,
                like_count=c.like_count or 0,
                reply_count=c.reply_count or 0,
                created_at=c.created_at,
                sentiment=c.sentiment or "neutral",
                sentiment_score=c.sentiment_score or 0.0,
                emotion_label=c.emotion_label,
            )
            for c in featured_comments
        ],
        sentiment_summary={
            "total": total,
            "positive": positive,
            "neutral": neutral,
            "negative": negative,
            "positive_ratio": (positive / total * 100) if total else 0,
            "negative_ratio": (negative / total * 100) if total else 0,
        },
        ai_brief={
            "summary": llm_summary or article.summary or (key_points[0] if key_points else "Chưa đủ nội dung để tạo tóm tắt."),
            "source": "llm" if llm_summary else "rule_based",
        },
        media_risk={
            "score": risk["score"],
            "level": risk["level"],
            "reasons": risk["reasons"],
        },
        key_points=key_points,
        implication=llm_implication or _article_implication(article.sentiment, negative_ratio, article.source),
        recommended_actions=actions,
        related_articles=[
            {
                "id": r.id,
                "title": r.title,
                "source": r.source,
                "sentiment": r.sentiment,
                "published_date": r.published_date.isoformat() if r.published_date else None,
            }
            for r in related_rows
        ],
        insight_pack=insight_pack,
        article_flow=article_flow,
    )


def _fetch_raw_html(url: str) -> str | None:
    """Tải HTML gốc (trích thân lại sau khi cập nhật parser)."""
    try:
        r = requests.get(
            url,
            timeout=14,
            headers={
                "User-Agent": _READER_UA,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            },
        )
        if r.status_code != 200 or not (r.text or "").strip():
            return None
        if len(r.text) < 400:
            return None
        return r.text
    except Exception:
        return None


@router.post("/{article_id}/reextract-body")
async def post_reextract_news_article_body(
    article_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Tải lại URL và gộp các đoạn thân đã parse vào NewsArticle.content
    (dùng khi bản crawl trước lẫn sidebar / không khớp vùng DOM mới).
    """
    article = db.query(NewsArticle).join(Topic).filter(
        NewsArticle.id == article_id,
        Topic.user_id == current_user.id,
    ).first()
    if not article:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin bài")
    raw_url = (article.source_url or "").split("#reputa-topic-", 1)[0].strip()
    if not raw_url.startswith("http"):
        raise HTTPException(status_code=400, detail="Bài không có URL hợp lệ để tải lại.")

    html = _fetch_raw_html(raw_url)
    if not html:
        raise HTTPException(status_code=502, detail="Không tải lại được HTML từ nguồn.")

    flow = extract_article_flow_from_html(html, raw_url)
    paras = []
    for b in flow:
        if b.get("type") != "paragraph":
            continue
        if b.get("variant") == "meta_links":
            continue
        t = (b.get("text") or "").strip()
        if t:
            paras.append(t)
    joined = "\n\n".join(paras).strip()

    prev_len = len((article.content or "").strip())
    if joined:
        article.content = joined
    db.commit()
    db.refresh(article)

    return {
        "ok": True,
        "paragraph_blocks": len(paras),
        "content_chars": len((article.content or "").strip()),
        "previous_content_chars": prev_len,
    }


@router.get("/{article_id}", response_model=NewsArticleOut)
async def get_news_article(
    article_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Lấy chi tiết tin bài"""
    article = db.query(NewsArticle).join(Topic).filter(
        NewsArticle.id == article_id,
        Topic.user_id == current_user.id
    ).first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin bài")
    
    # Increment view count
    article.view_count += 1
    db.commit()
    db.refresh(article)
    
    return NewsArticleOut.model_validate(article)


@router.get("/topics/{topic_id}/export")
async def export_news_csv(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Export tin bài của topic dưới dạng CSV"""
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    articles = db.query(NewsArticle).filter(NewsArticle.topic_id == topic_id).order_by(
        NewsArticle.created_at.desc()
    ).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "title", "source", "source_url", "sentiment", "sentiment_score",
        "published_date", "created_at", "author", "summary", "content"
    ])
    for a in articles:
        writer.writerow([
            a.id,
            a.title,
            a.source,
            a.source_url,
            a.sentiment,
            a.sentiment_score,
            a.published_date.isoformat() if a.published_date else "",
            a.created_at.isoformat() if a.created_at else "",
            a.author or "",
            (a.summary or "").replace("\n", " "),
            (a.content or "").replace("\n", " "),
        ])

    output.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="topic_{topic_id}_news.csv"'}
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers=headers)


@router.get("/topics/{topic_id}/export/excel")
async def export_news_excel(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Export tin bài của topic dưới dạng Excel"""
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    articles = db.query(NewsArticle).filter(NewsArticle.topic_id == topic_id).order_by(
        NewsArticle.created_at.desc()
    ).all()

    data = [{
        "id": a.id,
        "title": a.title,
        "source": a.source,
        "source_url": a.source_url,
        "sentiment": a.sentiment,
        "sentiment_score": a.sentiment_score,
        "published_date": a.published_date.isoformat() if a.published_date else "",
        "created_at": a.created_at.isoformat() if a.created_at else "",
        "author": a.author or "",
        "summary": a.summary or "",
        "content": a.content or "",
    } for a in articles]

    df = pd.DataFrame(data)
    output = io.BytesIO()
    df.to_excel(output, index=False)
    output.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="topic_{topic_id}_news.xlsx"'}
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=headers)


@router.get("/topics/{topic_id}/export/pdf")
async def export_news_pdf(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Export tin bài của topic dưới dạng PDF"""
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    articles = db.query(NewsArticle).filter(NewsArticle.topic_id == topic_id).order_by(
        NewsArticle.created_at.desc()
    ).all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()

    story = [
        Paragraph(f"Báo cáo chủ đề: {topic.name}", styles["Title"]),
        Spacer(1, 12),
    ]

    for idx, a in enumerate(articles, start=1):
        title = a.title or "Bình luận"
        sentiment = a.sentiment or "neutral"
        source = a.source or ""
        line = f"{idx}. {title} ({sentiment}) - {source}"
        story.append(Paragraph(line, styles["BodyText"]))
        if a.summary:
            story.append(Paragraph(a.summary, styles["BodyText"]))
        story.append(Spacer(1, 8))

    doc.build(story)
    buffer.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="topic_{topic_id}_news.pdf"'}
    return StreamingResponse(buffer, media_type="application/pdf", headers=headers)


@router.put("/{article_id}", response_model=NewsArticleOut)
async def update_news_article(
    article_id: int,
    article_data: NewsArticleUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Cập nhật tin bài"""
    article = db.query(NewsArticle).join(Topic).filter(
        NewsArticle.id == article_id,
        Topic.user_id == current_user.id
    ).first()
    
    if not article:
        raise HTTPException(status_code=404, detail="Không tìm thấy tin bài")
    
    if article_data.sentiment is not None:
        if article_data.sentiment not in ["positive", "neutral", "negative"]:
            raise HTTPException(status_code=400, detail="Sắc thái không hợp lệ")
        article.sentiment = article_data.sentiment
    if article_data.is_spam is not None:
        article.is_spam = article_data.is_spam
    if article_data.is_saved is not None:
        article.is_saved = article_data.is_saved
    
    db.commit()
    db.refresh(article)
    
    return NewsArticleOut.model_validate(article)
