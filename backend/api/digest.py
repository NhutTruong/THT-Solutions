"""
AI Daily Digest — automated summary of all monitoring activity.

Gemini được gọi có kiểm soát (cache TTL, circuit breaker trong llm_service).
Luôn có bản tóm tắt rule-based từ DB khi AI không khả dụng.
"""
from __future__ import annotations

import logging
import time as time_mod
from datetime import datetime, timedelta
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import get_current_active_user
from backend.config import settings
from backend.database import get_db
from backend.models import User, Topic, NewsArticle, Comment
from backend.services.llm_service import gemini_generate_with_meta
from backend.utils.topic_monitoring_scope import topic_narrative_profile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/digest", tags=["Digest"])

# Cache JSON response per user + cửa sổ giờ — tránh gọi Gemini mỗi GET.
_DIGEST_RESPONSE_CACHE: dict[tuple[int, int], tuple[float, str]] = {}


class DigestTopicSummary(BaseModel):
    topic_id: int
    topic_name: str
    total_articles: int
    total_comments: int
    positive_count: int
    neutral_count: int
    negative_count: int
    negative_ratio: float
    status: str
    top_articles: List[dict[str, Any]] = []
    # official_news: thanh sentiment = phân bổ nhãn model trên BL (không kết luận báo chính thống)
    narrative_profile: str = "mixed"


class DailyDigestOut(BaseModel):
    generated_at: datetime
    period_hours: int
    total_topics: int
    total_articles: int
    total_comments: int
    overall_negative_ratio: float
    overall_status: str
    topics: List[DigestTopicSummary]
    ai_briefing: Optional[str] = None
    key_risks: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)

    ai_available: bool = True
    ai_error_code: Optional[str] = None
    next_retry_at: Optional[datetime] = None
    digest_cache_hit: bool = False
    ai_rate_limited: bool = False
    ai_notice: Optional[str] = None


def _rule_based_digest_brief(
    *,
    hours: int,
    grand_articles: int,
    grand_comments: int,
    overall_ratio: float,
    topic_summaries: list[DigestTopicSummary],
    alert_topics: list[DigestTopicSummary],
    any_official_news: bool,
) -> str:
    """Luôn có nội dung — không phụ thuộc Gemini."""
    ranked = sorted(topic_summaries, key=lambda t: t.negative_ratio, reverse=True)
    hot = ", ".join(t.topic_name for t in ranked[:4])
    neg_hint = ""
    if alert_topics:
        off_alert = sum(1 for t in alert_topics if t.narrative_profile == "official_news")
        if off_alert and off_alert == len(alert_topics):
            neg_hint = f" Có {off_alert} chủ đề báo điện tử mức theo dõi (theo BL trên KG mạng, không kết luận báo)."
        elif off_alert:
            neg_hint = f" Cần chú ý {len(alert_topics)} chủ đề (trong đó có chủ đề báo điện tử — chỉ số từ BL crawl)."
        else:
            neg_hint = f" Cần chú ý {len(alert_topics)} chủ đề mức cảnh báo."
    ratio_line = (
        f"~{overall_ratio}% mẫu bình luận gắn nhãn tiêu cực (model) trên các chủ đề báo điện tử có BL; không mang ý đánh giá báo chính thống."
        if any_official_news and grand_comments > 0
        else (
            f"~{overall_ratio}% tín hiệu tiêu cực (ước lượng từ bài+BL trên chủ đề hỗn hợp/MXH)."
            if not any_official_news
            else "Chưa đủ bình luận crawl trên chủ đề báo điện tử để tổng hợp tỷ lệ BL — xem khối lượng tin."
        )
    )
    return (
        f"[Tóm tắt từ dữ liệu hệ thống — {hours} giờ gần nhất] "
        f"{grand_articles} bài viết, {grand_comments} bình luận. {ratio_line}{neg_hint}"
        + (f" Chủ đề nổi: {hot}." if hot else "")
    )


def _digest_ai_notice(meta: dict[str, Any]) -> Optional[str]:
    if meta.get("ai_rate_limited") or meta.get("ai_error_code") in ("circuit_open", "rate_limited"):
        return (
            "Tóm tắt AI (Gemini) tạm không khả dụng do giới hạn quota hoặc circuit breaker. "
            "Bản brief bên dưới được tạo từ thống kê thật trong cơ sở dữ liệu. "
            "Để dùng lại AI: kiểm tra billing Google AI Studio, đổi GEMINI_MODEL / GEMINI_FALLBACK_MODEL, "
            "hoặc chờ đến thời điểm next_retry_at."
        )
    if meta.get("ai_error_code") == "no_api_key":
        return (
            "Chưa cấu hình GEMINI_API_KEY / GOOGLE_API_KEY — hiển thị bản tóm tắt thống kê từ dữ liệu đã thu thập."
        )
    return None


def _generate_ai_briefing_cached(
    topics_data: list[dict],
    total_articles: int,
    total_comments: int,
) -> tuple[Optional[str], dict[str, Any]]:
    prompt_parts = []
    for t in topics_data[:10]:
        if t.get("narrative_profile") == "official_news":
            prompt_parts.append(
                f"- {t['topic_name']} [báo điện tử — không kết luận tone báo]: {t['total_articles']} tin, "
                f"{t['total_comments']} BL crawl; ~{t['negative_ratio']:.0f}% mẫu BL nhãn model 'tiêu cực' "
                f"(chỉ mô tả thảo luận KG mạng), trạng thái: {t['status']}"
            )
        else:
            prompt_parts.append(
                f"- {t['topic_name']}: {t['total_articles']} bài, "
                f"{t['negative_ratio']:.0f}% tiêu cực (bài+BL), trạng thái: {t['status']}"
            )
    context = "\n".join(prompt_parts)
    prompt = (
        "Bạn là chuyên gia phân tích truyền thông. Hãy viết bản TÓM TẮT HÀNG NGÀY "
        "dựa trên dữ liệu giám sát sau. Viết 4-6 câu, giọng chuyên nghiệp, súc tích, bằng tiếng Việt.\n"
        "QUAN TRỌNG: Với dòng có nhãn [báo điện tử — không kết luận tone báo], chỉ mô tả mức độ/phân bổ thảo luận "
        "trên không gian mạng (qua BL đã crawl), KHÔNG cho rằng báo chính thống ‘tích cực/tiêu cực’ và "
        "KHÔNG kết luận rủi ro uy tín toàn chủ đề — chỉ nêu quan sát có điều kiện.\n"
        "Với chủ đề khác (MXH/YouTube/hỗn hợp), có thể nêu điểm nóng phản hồi và gợi ý quản trị như thường.\n\n"
        f"Dữ liệu giám sát:\n"
        f"- Tổng: {total_articles} bài viết, {total_comments} bình luận\n"
        f"{context}"
    )
    return gemini_generate_with_meta(prompt)


def _parse_next_retry_iso(iso_s: Optional[str]) -> Optional[datetime]:
    if not iso_s:
        return None
    try:
        if iso_s.endswith("Z"):
            iso_s = iso_s[:-1] + "+00:00"
        return datetime.fromisoformat(iso_s)
    except Exception:
        return None


@router.get("/daily", response_model=DailyDigestOut)
async def get_daily_digest(
    hours: int = 24,
    refresh: bool = Query(False, description="Bỏ qua cache digest (vẫn tuân circuit Gemini)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Daily digest — cache theo DIGEST_AI_CACHE_SECONDS để không spam Gemini khi người dùng refresh UI.
    """
    hours = max(1, min(168, hours))
    since = datetime.utcnow() - timedelta(hours=hours)

    ttl = max(60, int(getattr(settings, "DIGEST_AI_CACHE_SECONDS", 3600) or 3600))
    ck = (current_user.id, hours)
    now_m = time_mod.monotonic()
    if not refresh and ck in _DIGEST_RESPONSE_CACHE:
        exp, raw = _DIGEST_RESPONSE_CACHE[ck]
        if now_m < exp:
            try:
                obj = DailyDigestOut.model_validate_json(raw)
                return obj.model_copy(update={"digest_cache_hit": True})
            except Exception:
                logger.debug("digest cache corrupt, rebuilding")

    topics = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True,
    ).all()

    if not topics:
        out = DailyDigestOut(
            generated_at=datetime.utcnow(),
            period_hours=hours,
            total_topics=0,
            total_articles=0,
            total_comments=0,
            overall_negative_ratio=0,
            overall_status="no_data",
            topics=[],
            ai_briefing="Chưa có chủ đề giám sát nào. Hãy thiết lập chủ đề tại trang Crawl & Giám sát.",
            ai_available=False,
            ai_error_code="no_topics",
            ai_notice="Chưa có chủ đề — không cần Gemini.",
        )
        _DIGEST_RESPONSE_CACHE[ck] = (now_m + min(ttl, 300), out.model_dump_json())
        return out

    topic_summaries: list[DigestTopicSummary] = []
    grand_articles = 0
    grand_comments = 0
    grand_negative = 0
    grand_denom = 0
    topics_data_for_ai = []
    any_official_news = False

    for topic in topics:
        profile = topic_narrative_profile(topic)
        official = profile == "official_news"
        if official:
            any_official_news = True

        article_counts = dict(db.query(
            func.lower(NewsArticle.sentiment),
            func.count(NewsArticle.id),
        ).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.created_at >= since,
        ).group_by(NewsArticle.sentiment).all())

        comment_counts = dict(db.query(
            func.lower(Comment.sentiment),
            func.count(Comment.id),
        ).join(NewsArticle).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.created_at >= since,
            Comment.created_at >= since,
        ).group_by(Comment.sentiment).all())

        pos = int(article_counts.get("positive", 0) or 0)
        neg = int(article_counts.get("negative", 0) or 0)
        total_articles = sum(int(v or 0) for v in article_counts.values())
        neu = max(0, total_articles - pos - neg)
        total_comments = sum(int(v or 0) for v in comment_counts.values())
        neg_comments = int(comment_counts.get("negative", 0) or 0)
        pos_comments = int(comment_counts.get("positive", 0) or 0)
        neu_comments = max(0, total_comments - pos_comments - neg_comments)

        if official:
            bar_pos, bar_neu, bar_neg = pos_comments, neu_comments, neg_comments
            if total_comments > 0:
                neg_ratio = round((neg_comments / max(1, total_comments)) * 100, 1)
                status = "stable"
                if neg_ratio >= 45:
                    status = "alert"
                elif neg_ratio >= 25:
                    status = "watch"
                grand_negative += neg_comments
                grand_denom += total_comments
            else:
                neg_ratio = 0.0
                status = "stable"
            top_order = (
                db.query(NewsArticle)
                .filter(NewsArticle.topic_id == topic.id, NewsArticle.created_at >= since)
                .order_by(NewsArticle.created_at.desc())
                .limit(3)
                .all()
            )
        else:
            bar_pos, bar_neu, bar_neg = pos, neu, neg
            total_items = total_articles + total_comments
            total_neg = neg + neg_comments
            neg_ratio = round((total_neg / max(1, total_items)) * 100, 1)
            status = "stable"
            if neg_ratio >= 45:
                status = "alert"
            elif neg_ratio >= 25:
                status = "watch"
            grand_negative += total_neg
            grand_denom += total_items
            top_order = (
                db.query(NewsArticle)
                .filter(NewsArticle.topic_id == topic.id, NewsArticle.created_at >= since)
                .order_by(
                    (NewsArticle.sentiment == "negative").desc(),
                    NewsArticle.created_at.desc(),
                )
                .limit(3)
                .all()
            )

        top_articles_data = [
            {
                "article_id": a.id,
                "title": a.title,
                "sentiment": a.sentiment,
                "source": a.source,
                "source_url": a.source_url or "",
            }
            for a in top_order
        ]

        summary = DigestTopicSummary(
            topic_id=topic.id,
            topic_name=topic.name,
            total_articles=total_articles,
            total_comments=total_comments,
            positive_count=bar_pos,
            neutral_count=bar_neu,
            negative_count=bar_neg,
            negative_ratio=neg_ratio,
            status=status,
            top_articles=top_articles_data,
            narrative_profile=profile,
        )
        topic_summaries.append(summary)
        topics_data_for_ai.append({
            "topic_name": topic.name,
            "narrative_profile": profile,
            "total_articles": total_articles,
            "total_comments": total_comments,
            "negative_ratio": neg_ratio,
            "status": status,
        })

        grand_articles += total_articles
        grand_comments += total_comments

    overall_ratio = round((grand_negative / max(1, grand_denom)) * 100, 1)
    overall_status = "stable"
    if overall_ratio >= 45:
        overall_status = "alert"
    elif overall_ratio >= 25:
        overall_status = "watch"

    key_risks = []
    recommendations = []
    alert_topics = [t for t in topic_summaries if t.status == "alert"]
    watch_topics = [t for t in topic_summaries if t.status == "watch"]

    alert_off = [t for t in alert_topics if t.narrative_profile == "official_news"]
    alert_mix = [t for t in alert_topics if t.narrative_profile != "official_news"]
    watch_off = [t for t in watch_topics if t.narrative_profile == "official_news"]
    watch_mix = [t for t in watch_topics if t.narrative_profile != "official_news"]

    if alert_mix:
        names = ", ".join(t.topic_name for t in alert_mix[:3])
        key_risks.append(f"Chủ đề cảnh báo đỏ: {names}")
        recommendations.append("Ưu tiên phản hồi chính thức trong 2-4 giờ cho các chủ đề có tỷ lệ tiêu cực cao.")
    if alert_off:
        names = ", ".join(t.topic_name for t in alert_off[:3])
        key_risks.append(f"Theo dõi sát diễn biến thảo luận (BL) trên KG mạng — chủ đề báo: {names}")
        recommendations.append(
            "Với chủ đề chỉ báo điện tử: đối chiếu đa nguồn; không coi nhãn sentiment bài/BL là xét định báo chính thống hay kết luận toàn bộ chủ đề."
        )
    if watch_mix:
        names = ", ".join(t.topic_name for t in watch_mix[:3])
        key_risks.append(f"Chủ đề cần theo dõi: {names}")
        recommendations.append("Chuẩn bị Q&A cho CSKH về các vấn đề đang được quan tâm.")
    if watch_off:
        names = ", ".join(t.topic_name for t in watch_off[:3])
        key_risks.append(f"Mức BL tiêu cực (model) đáng kể — chỉ dùng làm chỉ báo KG mạng, chủ đề báo: {names}")
        recommendations.append("Tiếp tục theo dõi comment crawl; không kết luận ‘tone’ chủ đề hay uy tế báo từ thống kê máy.")

    if not key_risks:
        recommendations.append(
            "Tình hình ổn định trong cửa sổ đang xem — tiếp tục giám sát (báo điện tử: ưu tiên đọc diễn biến thảo luận, không ép khung tích cực/tiêu cực cho báo chủ trương)."
        )

    rule_brief = _rule_based_digest_brief(
        hours=hours,
        grand_articles=grand_articles,
        grand_comments=grand_comments,
        overall_ratio=overall_ratio,
        topic_summaries=topic_summaries,
        alert_topics=alert_topics,
        any_official_news=any_official_news,
    )

    ai_text, ai_meta = _generate_ai_briefing_cached(topics_data_for_ai, grand_articles, grand_comments)
    ai_notice = _digest_ai_notice(ai_meta)

    if ai_text:
        ai_briefing = ai_text
        digest_ai_ok = True
    else:
        ai_briefing = rule_brief
        digest_ai_ok = False

    topic_summaries.sort(key=lambda t: t.negative_ratio, reverse=True)

    next_retry = _parse_next_retry_iso(ai_meta.get("next_retry_at_iso"))

    out = DailyDigestOut(
        generated_at=datetime.utcnow(),
        period_hours=hours,
        total_topics=len(topics),
        total_articles=grand_articles,
        total_comments=grand_comments,
        overall_negative_ratio=overall_ratio,
        overall_status=overall_status,
        topics=topic_summaries,
        ai_briefing=ai_briefing,
        key_risks=key_risks,
        recommendations=recommendations,
        ai_available=digest_ai_ok,
        ai_error_code=(None if ai_text else ai_meta.get("ai_error_code")),
        next_retry_at=next_retry,
        digest_cache_hit=False,
        ai_rate_limited=bool(ai_meta.get("ai_rate_limited")),
        ai_notice=ai_notice,
    )

    try:
        _DIGEST_RESPONSE_CACHE[ck] = (now_m + ttl, out.model_dump_json())
    except Exception:
        pass

    return out
