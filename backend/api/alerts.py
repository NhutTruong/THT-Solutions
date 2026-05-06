"""
Alert endpoints (Email/Telegram)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from datetime import datetime, timedelta
from typing import Any, Optional
import json
import re

from backend.database import get_db
from backend.auth import get_current_active_user
from backend.models import (
    User,
    Topic,
    NewsArticle,
    Comment,
    Alert,
    UserAlertDismissal,
    MonitoredPage,
    MonitoredPost,
    PageComment,
)
from urllib.parse import urlparse

from backend.schemas import (
    AlertOut,
    HeatAlertInsightOut,
    AdvisoryPlanOut,
    AlertAdviseResponse,
    AlertDismissIn,
    AlertDismissOut,
)
from backend.services.heat_alert_insight_service import batch_diagnostic_previews, get_heat_alert_insight
from backend.utils.alert_service import send_alert
from backend.config import settings
from backend.utils.text_processing import parse_sensitive_keywords
from backend.services.gemini_service import generate_alert_advisory
from backend.utils.topic_monitoring_scope import topic_is_news_electronic_only
from backend.services.topic_alert_engine import (
    evaluate_topic_alerts,
    internal_alert_health_snapshot,
    run_topic_evaluation_for_user_id,
)

router = APIRouter(prefix="/alerts", tags=["Alerts"])


def _effective_list_min_count(requested: int) -> int:
    """Khi ALERT_PREVIEW_MODE: hạ min_count cho list ‘cảnh báo nóng’ (không ghi DB)."""
    if getattr(settings, "ALERT_PREVIEW_MODE", False):
        pv = int(getattr(settings, "ALERT_PREVIEW_MIN_COUNT", 5) or 5)
        return max(3, min(int(requested), pv))
    return max(1, int(requested))


def _preview_near_miss_alert_out(
    db: Session,
    user: User,
    days: int,
    min_c: int,
    spike: float,
    now: datetime,
) -> AlertOut | None:
    """Một thẻ LOW khi bật preview và không có chủ đề nào vượt ngưỡng trong list động."""
    _, diag = evaluate_topic_alerts(
        db,
        user,
        days=days,
        min_count=min_c,
        spike_ratio=spike,
        persist=False,
    )
    if not diag:
        return None

    def _score(d: dict[str, Any]) -> tuple[float, int]:
        m = d.get("metrics") or {}
        ratio = float(m.get("ratio") or 0)
        total = max(
            int(m.get("comment_total", 0) or 0),
            int(m.get("article_total", 0) or 0),
        )
        return (ratio, total)

    diag_sorted = sorted(diag, key=_score, reverse=True)
    best = diag_sorted[0]
    sr = best.get("silence_reason") or "Chưa đủ tín hiệu trong cửa sổ."
    m = best.get("metrics") or {}
    neg = int(m.get("comment_negative", m.get("article_negative", 0)) or 0)
    tot = max(
        int(m.get("comment_total", m.get("article_total", 0)) or 0),
        1,
    )
    ratio = float(m.get("ratio") or 0)

    summ = (
        f"[Demo] Gần ngưỡng nhất hiện tại · «{(best.get('topic_name') or '?')}»: {sr}"
    )

    return AlertOut(
        alert_type="preview_near_miss",
        source_type="topic",
        source_id=int(best["topic_id"]),
        source_name=str(best.get("topic_name") or "Chủ đề"),
        topic_id=int(best["topic_id"]),
        topic_name=str(best.get("topic_name") or ""),
        severity="LOW",
        negative_ratio=round(min(1.0, ratio), 4),
        negative_count=neg,
        total_count=tot,
        window_days=days,
        created_at=now,
        summary_line=summ[:900],
        heat_source_subtype="demo_preview",
    )


def _topic_dismiss_key(topic_id: int, heat_subtype: str, alert_type: str) -> str:
    sub = (heat_subtype or "generic").strip()[:96]
    at = (alert_type or "").strip()[:96]
    return f"topic:{int(topic_id)}:{sub}:{at}"


def _active_dismiss_key_set(db: Session, user_id: int) -> set[str]:
    now = datetime.utcnow()
    rows = (
        db.query(UserAlertDismissal.dismiss_key)
        .filter(UserAlertDismissal.user_id == user_id, UserAlertDismissal.expires_at > now)
        .all()
    )
    return {r[0] for r in rows}


def _topic_card_is_dismissed(card: AlertOut, keys: set[str]) -> bool:
    if (card.source_type or "") != "topic" or card.topic_id is None:
        return False
    k = _topic_dismiss_key(int(card.topic_id), card.heat_source_subtype or "", card.alert_type or "")
    return k in keys


def _parse_counts_from_message(msg: str) -> tuple[int, int]:
    text = msg or ""
    m = re.search(r"(\d+)\s*/\s*(\d+)", text)
    if not m:
        return 0, 0
    try:
        return int(m.group(1)), int(m.group(2))
    except Exception:
        return 0, 0


def _parse_page_name_from_message(msg: str) -> str:
    text = (msg or "").strip()
    for rx in (
        re.compile(r"Bài viết trên\s+(.+?)\s+có tỷ lệ", re.I),
        re.compile(r"Bài trên\s+(.+?):\s*\d+/\d+", re.I),
    ):
        m = rx.search(text)
        if m:
            return (m.group(1) or "").strip()
    return "Page Monitor"


ALERT_META_MARKER = "__ALERT_META__ "


def extract_page_monitor_alert_meta(message: Optional[str]) -> dict[str, Any]:
    txt = message or ""
    idx = txt.rfind(ALERT_META_MARKER)
    if idx < 0:
        return {}
    raw = txt[idx + len(ALERT_META_MARKER) :].strip()
    try:
        out = json.loads(raw)
        return out if isinstance(out, dict) else {}
    except Exception:
        return {}


def _resolve_fallback_monitor_ids(db: Session, user_id: int, msg: str) -> tuple[Optional[int], Optional[int]]:
    """Nguồn cảnh báo cũ: thử ghép URL bài hoặc tên Page Monitor."""
    text = msg or ""
    m = re.search(r"URL:\s*(\S+)", text)
    candidate_url = ""
    if m:
        candidate_url = (m.group(1) or "").strip()

    base_q = db.query(MonitoredPost.id, MonitoredPost.page_id).join(
        MonitoredPage,
        MonitoredPost.page_id == MonitoredPage.id,
    ).filter(MonitoredPage.user_id == user_id)

    if candidate_url:
        hit = (
            base_q.filter(MonitoredPost.post_url == candidate_url).first()
            or base_q.filter(MonitoredPost.post_url.startswith(candidate_url[:120])).first()
            or (
                db.query(MonitoredPost.id, MonitoredPost.page_id)
                .join(MonitoredPage, MonitoredPost.page_id == MonitoredPage.id)
                .filter(MonitoredPage.user_id == user_id, MonitoredPost.post_url.ilike(f"%{candidate_url[-40:]}%"))
                .first()
            )
        )
        if hit:
            return int(hit.page_id), int(hit.id)

    page_name_guess = _parse_page_name_from_message(text)
    page_row = (
        db.query(MonitoredPage)
        .filter(
            MonitoredPage.user_id == user_id,
            MonitoredPage.name == page_name_guess,
        )
        .first()
    )
    return (int(page_row.id), None) if page_row else (None, None)


def classify_monitor_alert_subtype(pg: Optional[MonitoredPage], *, post_row_id: Optional[int]) -> Optional[str]:
    if not pg:
        return None
    if (pg.page_type or "").lower() == "youtube":
        return "youtube_video" if post_row_id else "youtube_channel"
    return "social_monitor"


_MARKET_WATCH_SUBSTR = (
    "tỷ giá",
    "ty gia",
    "giá vàng",
    "gia vang",
    "vàng sjc",
    "sjc",
    "lãi suất",
    "lai suat",
    "chứng khoán",
    "chung khoan",
    "hối đoái",
    "hoi doai",
    "usd",
    "bitcoin",
    " fed",
    " ecb",
    " cpi ",
    " gdp ",
    "forex",
    "thị trường",
    "thi truong",
    "vĩ mô",
    "vi mo",
    "lạm phát",
    "lam phat",
)


def _infer_topic_entity_role(topic: Topic) -> str:
    blob = f'{topic.name or ""} {topic.main_keyword or ""}'.lower()
    if any(h in blob for h in _MARKET_WATCH_SUBSTR):
        return "market_watch"
    return "brand_or_page"


def _short_news_source_label(source: str, source_url: str) -> str:
    s = (source or "").strip().lower()
    if s:
        return s[:28]
    try:
        h = (urlparse(source_url or "").hostname or "").lower().replace("www.", "")
        return (h.split(".")[0] if h else "web")[:28]
    except Exception:
        return "web"


def _severity_hint_from_ratio(negative: int, total: int, ratio: float) -> str:
    if total < 5:
        return "low"
    r = ratio if ratio <= 1.0 else ratio / 100.0
    if r >= 0.62 and negative >= 12:
        return "high"
    if r >= 0.38 and negative >= 6:
        return "medium"
    return "low"


def _allow_press_statement(
    *,
    entity_role: str,
    severity_hint: str,
    negative: int,
    total: int,
    ratio: float,
) -> bool:
    if entity_role == "market_watch":
        return False
    r = ratio if ratio <= 1.0 else ratio / 100.0
    if severity_hint == "high" and total >= 8 and negative >= 6:
        return True
    if severity_hint == "medium" and total >= 18 and r >= 0.42:
        return True
    return False


def _topic_advise_metrics_and_evidence(db: Session, topic: Topic, days: int) -> tuple[dict[str, Any], list[str], str]:
    start_date = datetime.utcnow() - timedelta(days=days)
    official_news = topic_is_news_electronic_only(topic)

    a_base = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic.id,
        NewsArticle.created_at >= start_date,
    )
    a_tot = int(a_base.with_entities(func.count(NewsArticle.id)).scalar() or 0)
    a_neg = int(
        a_base.filter(NewsArticle.sentiment == "negative").with_entities(func.count(NewsArticle.id)).scalar()
        or 0
    )

    c_base = db.query(Comment).join(NewsArticle).filter(
        NewsArticle.topic_id == topic.id,
        Comment.created_at >= start_date,
    )
    c_tot = int(c_base.with_entities(func.count(Comment.id)).scalar() or 0)
    c_neg = int(c_base.filter(Comment.sentiment == "negative").with_entities(func.count(Comment.id)).scalar() or 0)

    lines: list[str] = []
    if official_news:
        p_tot, p_neg = c_tot, c_neg
        ratio = (p_neg / p_tot) if p_tot else 0.0
        sev = _severity_hint_from_ratio(p_neg, p_tot, ratio)

        recent_arts = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= start_date,
            )
            .order_by(NewsArticle.created_at.desc())
            .limit(8)
            .all()
        )
        for art in recent_arts:
            src = _short_news_source_label(art.source, art.source_url)
            ttl = ((art.title or "").strip()).replace("\n", " ")
            if len(ttl) > 200:
                ttl = ttl[:197] + "…"
            lines.append(f"[tin thu thập · {src}] {ttl}")

        neg_cm = (
            db.query(Comment, NewsArticle)
            .join(NewsArticle, Comment.article_id == NewsArticle.id)
            .filter(
                NewsArticle.topic_id == topic.id,
                Comment.created_at >= start_date,
                Comment.sentiment == "negative",
            )
            .order_by(Comment.created_at.desc())
            .limit(6)
            .all()
        )
        for cm, art in neg_cm:
            src = _short_news_source_label(art.source, art.source_url)
            tx = ((cm.comment_text or "").strip()).replace("\n", " ")
            if len(tx) > 260:
                tx = tx[:257] + "…"
            lines.append(f"[BL · nhãn model tiêu cực · {src}] {tx}")

        metrics: dict[str, Any] = {
            "window_days": days,
            "article_negative": a_neg,
            "article_total": a_tot,
            "comment_negative": c_neg,
            "comment_total": c_tot,
            "negative_count": p_neg,
            "total_count": p_tot,
            "negative_ratio": round(ratio, 4),
            "sources_profile": "báo_điện_tử_chỉ báo KG mạng (BL); không xét sentiment bài làm chỉ báo uy tế báo",
            "narrative_profile": "official_news",
        }
        return metrics, lines[:14], sev

    if a_tot >= 8 or c_tot < 8:
        p_tot, p_neg = a_tot, a_neg
    elif c_tot >= 8:
        p_tot, p_neg = c_tot, c_neg
    else:
        p_tot = max(a_tot, c_tot)
        p_neg = a_neg if a_tot >= c_tot else c_neg

    ratio = (p_neg / p_tot) if p_tot else 0.0
    sev = _severity_hint_from_ratio(p_neg, p_tot, ratio)

    neg_arts = (
        db.query(NewsArticle)
        .filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.created_at >= start_date,
            NewsArticle.sentiment == "negative",
        )
        .order_by(NewsArticle.created_at.desc())
        .limit(8)
        .all()
    )
    for art in neg_arts:
        src = _short_news_source_label(art.source, art.source_url)
        ttl = ((art.title or "").strip()).replace("\n", " ")
        if len(ttl) > 200:
            ttl = ttl[:197] + "…"
        lines.append(f"[báo · {src}] {ttl}")

    neg_cm = (
        db.query(Comment, NewsArticle)
        .join(NewsArticle, Comment.article_id == NewsArticle.id)
        .filter(
            NewsArticle.topic_id == topic.id,
            Comment.created_at >= start_date,
            Comment.sentiment == "negative",
        )
        .order_by(Comment.created_at.desc())
        .limit(6)
        .all()
    )
    for cm, art in neg_cm:
        src = _short_news_source_label(art.source, art.source_url)
        tx = ((cm.comment_text or "").strip()).replace("\n", " ")
        if len(tx) > 260:
            tx = tx[:257] + "…"
        lines.append(f"[bình luận tin · {src}] {tx}")

    metrics: dict[str, Any] = {
        "window_days": days,
        "article_negative": a_neg,
        "article_total": a_tot,
        "comment_negative": c_neg,
        "comment_total": c_tot,
        "negative_count": p_neg,
        "total_count": p_tot,
        "negative_ratio": round(ratio, 4),
        "sources_profile": "báo_điện_tử + bình luận tin crawl trong cửa sổ chủ đề",
        "narrative_profile": "mixed",
    }

    return metrics, lines[:14], sev


def _page_monitor_metrics_and_evidence(db: Session, page: MonitoredPage, days: int) -> tuple[dict[str, Any], list[str], str]:
    cutoff = datetime.utcnow() - timedelta(days=days)
    posts = (
        db.query(MonitoredPost)
        .filter(MonitoredPost.page_id == page.id)
        .filter(or_(MonitoredPost.created_at >= cutoff, MonitoredPost.updated_at >= cutoff))
        .order_by(MonitoredPost.updated_at.desc(), MonitoredPost.created_at.desc())
        .limit(24)
        .all()
    )
    if len(posts) < 4:
        posts = (
            db.query(MonitoredPost)
            .filter(MonitoredPost.page_id == page.id)
            .order_by(MonitoredPost.updated_at.desc(), MonitoredPost.created_at.desc())
            .limit(24)
            .all()
        )

    tot_comments = sum(int(p.total_comments or 0) for p in posts)
    neg_comments = sum(int(p.negative_count or 0) for p in posts)
    ratio = neg_comments / max(1.0, float(tot_comments))
    sev = _severity_hint_from_ratio(neg_comments, tot_comments, ratio)

    pt = (page.page_type or "").lower()
    mode_key = "youtube_channel" if pt == "youtube" else "page_social"
    post_label = "YouTube · bài/video" if pt == "youtube" else "MXH · bài"
    cx_label_suffix = "YouTube" if pt == "youtube" else "MXH"

    lines: list[str] = []
    sorted_posts = sorted(
        posts,
        key=lambda p: (int(p.negative_count or 0), int(p.total_comments or 0)),
        reverse=True,
    )[:5]
    for p in sorted_posts:
        blob = (p.content_text or "").strip().replace("\n", " ")
        if not blob and p.post_url:
            blob = (p.post_url or "")[:120]
        if len(blob) > 210:
            blob = blob[:207] + "…"
        if blob:
            lines.append(f"[{post_label}] {blob}")

        neg_coms = (
            db.query(PageComment)
            .filter(PageComment.post_id == p.id, PageComment.sentiment == "negative")
            .order_by(PageComment.created_at.desc())
            .limit(3)
            .all()
        )
        for c in neg_coms:
            tx = ((c.comment_text or "").strip()).replace("\n", " ")
            if len(tx) > 260:
                tx = tx[:257] + "…"
            lines.append(f"[bình luận {cx_label_suffix}] {tx}")

    metrics: dict[str, Any] = {
        "window_days": days,
        "monitoring_mode_hint": mode_key,
        "posts_in_window_sample": len(posts),
        "negative_count": neg_comments,
        "total_count": tot_comments,
        "negative_ratio": round(ratio, 4),
        "page_type": page.page_type or "fanpage",
    }
    return metrics, lines[:14], sev


def build_monitor_hot_summary(days: int, neg: int, tot: int, ratio: float) -> str:
    r = float(ratio or 0.0)
    if r > 1.0:
        r = r / 100.0
    p = round(r * 100, 1)
    return f"Tiêu cực ~{p}% trong cửa sổ {days} ngày ({neg}/{tot} mẫu)." if tot > 0 else "Tín hiệu tiêu cực từ nguồn giám sát."


@router.post("/test")
async def test_alert(
    message: str = Query("Test alert from Reputa"),
    channel: Optional[str] = Query("both", description="email|telegram|both"),
    current_user: User = Depends(get_current_active_user),
):
    subject = f"[Reputa] Test alert by {current_user.email}"
    result = send_alert(subject, message, channel=channel)
    return {"sent": result}


@router.post("/check")
async def check_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    days: int = Query(7, ge=1, le=365),
    negative_threshold: float = Query(0.4, ge=0.0, le=1.0),
    min_count: int = Query(20, ge=1, le=100000),
    topic_id: Optional[int] = Query(None),
    channel: Optional[str] = Query("both", description="email|telegram|both"),
):
    """
    Send alert if negative ratio >= threshold.
    """
    start_date = datetime.utcnow() - timedelta(days=days)

    base = db.query(NewsArticle).join(Topic).filter(
        Topic.user_id == current_user.id,
        NewsArticle.created_at >= start_date
    )
    if topic_id:
        base = base.filter(Topic.id == topic_id)

    total = base.with_entities(func.count(NewsArticle.id)).scalar() or 0
    negative = base.filter(NewsArticle.sentiment == "negative").with_entities(
        func.count(NewsArticle.id)
    ).scalar() or 0

    ratio = (negative / total) if total else 0.0
    triggered = total >= min_count and ratio >= negative_threshold

    if triggered:
        title = "Cảnh báo rủi ro truyền thông"
        body = (
            f"Tổng tin/bình luận: {total}\n"
            f"Tiêu cực: {negative}\n"
            f"Tỷ lệ tiêu cực: {ratio:.2%}\n"
            f"Khoảng thời gian: {days} ngày\n"
        )
        send_alert(f"[Reputa] {title}", body, channel=channel)

    return {
        "triggered": triggered,
        "total": total,
        "negative": negative,
        "ratio": round(ratio, 4),
        "days": days,
        "threshold": negative_threshold,
        "min_count": min_count,
    }


@router.post("/evaluate-now")
async def evaluate_alerts_now(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Đánh giá ngay cảnh báo chủ đề (cùng logic scheduler) — gọi sau crawl / quét MXH thay vì chờ cron.
    """
    n, diag = run_topic_evaluation_for_user_id(db, current_user.id, persist=True)
    return {
        "topics_alerted": n,
        "topics_evaluated": len(diag),
        "ok": True,
    }


@router.get("/readiness")
async def alerts_readiness(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    days: int = Query(7, ge=1, le=365),
    spike_ratio: float = Query(1.5, ge=1.1, le=10.0),
    min_count: int = Query(5, ge=1, le=100000),
):
    """
    Không tạo cảnh báo — trả vì sao từng chủ đề chưa kích hoạt (silence_reason) + cờ hạ tầng.
    """
    eff = _effective_list_min_count(min_count)
    _, diag = evaluate_topic_alerts(
        db,
        current_user,
        days=days,
        min_count=eff,
        spike_ratio=spike_ratio,
        persist=False,
    )
    return {
        "backend": internal_alert_health_snapshot(),
        "window_days": days,
        "min_count_used": eff,
        "topics": diag,
    }


@router.get("/active", response_model=list[AlertOut])
async def list_active_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    days: int = Query(7, ge=1, le=365),
    spike_ratio: float = Query(1.5, ge=1.1, le=10.0),
    min_count: int = Query(5, ge=1, le=100000),
):
    """
    Alert nếu tỷ lệ tiêu cực vượt ngưỡng chủ đề hoặc tăng đột biến theo thời gian.
    """
    now = datetime.utcnow()
    start_date = now - timedelta(days=days)
    prev_start = start_date - timedelta(days=days)
    eff_min_count = _effective_list_min_count(min_count)

    topics = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).all()

    sensitive_keywords = parse_sensitive_keywords(settings.COMMENT_SENSITIVE_KEYWORDS)
    results: list[AlertOut] = []
    for topic in topics:
        news_only_official = topic_is_news_electronic_only(topic)
        threshold = topic.negative_threshold or 0.3

        if not news_only_official:
            base = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= start_date
            )
            total = base.with_entities(func.count(NewsArticle.id)).scalar() or 0
            negative = base.filter(NewsArticle.sentiment == "negative").with_entities(
                func.count(NewsArticle.id)
            ).scalar() or 0
            ratio = (negative / total) if total else 0.0

            prev_base = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= prev_start,
                NewsArticle.created_at < start_date
            )
            prev_negative = prev_base.filter(NewsArticle.sentiment == "negative").with_entities(
                func.count(NewsArticle.id)
            ).scalar() or 0

            spike = prev_negative > 0 and negative / prev_negative >= spike_ratio
            triggered = total >= eff_min_count and (ratio >= threshold or spike)
            if triggered:
                severity = "LOW"
                if ratio >= max(0.6, threshold * 1.5) or negative >= 20:
                    severity = "HIGH"
                elif ratio >= threshold:
                    severity = "MEDIUM"

                alert_type = "ratio" if ratio >= threshold else "spike"
                pct_news = round(ratio * 100, 1) if ratio else 0.0
                summ_news = f"Bài crawl chủ đề ~{pct_news}% tiêu cực · {negative}/{total} mẫu · {days} ngày."
                results.append(AlertOut(
                    alert_type=alert_type,
                    source_type="topic",
                    source_id=topic.id,
                    source_name=topic.name,
                    topic_id=topic.id,
                    topic_name=topic.name,
                    severity=severity,
                    negative_ratio=round(ratio, 4),
                    negative_count=negative,
                    total_count=total,
                    window_days=days,
                    created_at=now,
                    summary_line=summ_news,
                    heat_source_subtype="news_topic",
                ))

        comment_base = db.query(Comment).join(
            NewsArticle, Comment.news_article_id == NewsArticle.id
        ).filter(
            NewsArticle.topic_id == topic.id,
            Comment.created_at >= start_date,
        )
        comment_total = comment_base.with_entities(func.count(Comment.id)).scalar() or 0
        comment_negative = comment_base.filter(Comment.sentiment == "negative").with_entities(
            func.count(Comment.id)
        ).scalar() or 0
        comment_ratio = (comment_negative / comment_total) if comment_total else 0.0

        sensitive_count = 0
        if sensitive_keywords:
            for kw in sensitive_keywords:
                sensitive_count += comment_base.filter(Comment.comment_text.ilike(f"%{kw}%")).with_entities(
                    func.count(Comment.id)
                ).scalar() or 0

        if comment_total >= eff_min_count and (comment_ratio >= threshold or sensitive_count >= 3):
            severity = "LOW"
            if comment_ratio >= max(0.6, threshold * 1.5) or comment_negative >= 20:
                severity = "HIGH"
            elif comment_ratio >= threshold:
                severity = "MEDIUM"
            alert_type = "comments_ratio" if comment_ratio >= threshold else "comments_sensitive"
            pct_cm = round(comment_ratio * 100, 1) if comment_ratio else 0.0
            if news_only_official:
                summ_cm = (
                    f"Báo/KGM: BL crawl có ~{pct_cm}% mẫu nhãn model ‘tiêu cực’ · {comment_negative}/{comment_total} · {days} ngày "
                    "(chỉ mô tả thảo luận online — không suy ra tone báo chính thống hay kết luận chủ đề)."
                )
            else:
                summ_cm = f"Bình luận tin crawl ~{pct_cm}% tiêu cực · {comment_negative}/{comment_total} mẫu · {days} ngày."
            results.append(AlertOut(
                alert_type=alert_type,
                source_type="topic",
                source_id=topic.id,
                source_name=topic.name,
                topic_id=topic.id,
                topic_name=topic.name,
                severity=severity,
                negative_ratio=round(comment_ratio, 4),
                negative_count=comment_negative,
                total_count=comment_total,
                window_days=days,
                created_at=now,
                summary_line=summ_cm,
                heat_source_subtype="news_comments",
            ))

        # Chủ đề chỉ báo điện tử + thiếu BL: khớp engine — chỉ báo từ tin khi đủ mẫu bài + ngưỡng/spike.
        if news_only_official and comment_total < eff_min_count:
            art_min = max(3, int(getattr(settings, "ALERT_NEWS_ONLY_ARTICLE_FALLBACK_MIN", 5) or 5))
            nw_base = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= start_date,
            )
            nw_total = nw_base.with_entities(func.count(NewsArticle.id)).scalar() or 0
            nw_negative = (
                nw_base.filter(NewsArticle.sentiment == "negative")
                .with_entities(func.count(NewsArticle.id))
                .scalar()
                or 0
            )
            nw_ratio = (nw_negative / nw_total) if nw_total else 0.0
            nw_prev = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= prev_start,
                NewsArticle.created_at < start_date,
            )
            nw_prev_neg = (
                nw_prev.filter(NewsArticle.sentiment == "negative")
                .with_entities(func.count(NewsArticle.id))
                .scalar()
                or 0
            )
            nw_spike = nw_prev_neg > 0 and nw_negative / nw_prev_neg >= spike_ratio
            nw_triggered = nw_total >= art_min and (nw_ratio >= threshold or nw_spike)
            if nw_triggered:
                severity_fb = "LOW"
                if nw_ratio >= max(0.6, threshold * 1.5) or nw_negative >= 20:
                    severity_fb = "HIGH"
                elif nw_ratio >= threshold or nw_spike:
                    severity_fb = "MEDIUM"
                pct_fb = round(nw_ratio * 100, 1) if nw_ratio else 0.0
                summ_fb = (
                    f"Chủ đề báo: BL chỉ có {comment_total} mẫu (< ngưỡng {eff_min_count}). "
                    f"Chỉ báo từ sentiment tin: ~{pct_fb}% âm · {nw_negative}/{nw_total} bài · {days} ngày."
                )
                results.append(AlertOut(
                    alert_type="news_article_fallback",
                    source_type="topic",
                    source_id=topic.id,
                    source_name=topic.name,
                    topic_id=topic.id,
                    topic_name=topic.name,
                    severity=severity_fb,
                    negative_ratio=round(nw_ratio, 4),
                    negative_count=nw_negative,
                    total_count=nw_total,
                    window_days=days,
                    created_at=now,
                    summary_line=summ_fb,
                    heat_source_subtype="news_topic_article_fallback",
                ))

    # Hợp nhất cảnh báo từ page/shop monitor đã lưu trong bảng alerts_v2.
    stored_page_alerts = db.query(Alert).filter(
        Alert.user_id == current_user.id,
        Alert.created_at >= start_date,
        Alert.is_resolved == False,
        Alert.alert_type.in_(["page_monitor_negative"]),
    ).order_by(Alert.created_at.desc()).limit(100).all()

    page_monitor_cards: list[dict[str, Any]] = []

    for row in stored_page_alerts:
        raw_msg = row.message or ""
        neg_count, total_count = _parse_counts_from_message(raw_msg)
        meta = extract_page_monitor_alert_meta(raw_msg)
        hint_name = meta.get("channel_label") or _parse_page_name_from_message(raw_msg)
        page_id: Optional[int] = None
        post_id: Optional[int] = None
        artifact_url: Optional[str] = (meta.get("post_url") or "").strip() or None

        if meta.get("monitor_page_id") is not None:
            try:
                mpid = int(meta["monitor_page_id"])
                pg_ck = db.query(MonitoredPage).filter(
                    MonitoredPage.id == mpid,
                    MonitoredPage.user_id == current_user.id,
                ).first()
                if pg_ck:
                    page_id = mpid
            except Exception:
                pass

        if meta.get("monitor_post_id") is not None and page_id:
            try:
                spid = int(meta["monitor_post_id"])
                pst_hit = (
                    db.query(MonitoredPost)
                    .join(MonitoredPage, MonitoredPost.page_id == MonitoredPage.id)
                    .filter(
                        MonitoredPage.user_id == current_user.id,
                        MonitoredPost.id == spid,
                        MonitoredPost.page_id == page_id,
                    )
                    .first()
                )
                if pst_hit:
                    post_id = int(pst_hit.id)
                    artifact_url = artifact_url or (pst_hit.post_url or "").strip() or artifact_url
            except Exception:
                pass

        if page_id is None or post_id is None:
            fb_pid, fb_pst = _resolve_fallback_monitor_ids(db, current_user.id, raw_msg)
            if fb_pid:
                page_id = page_id or fb_pid
            if fb_pst:
                post_id = post_id or fb_pst

        pg_final = (
            db.query(MonitoredPage).filter(
                MonitoredPage.id == page_id,
                MonitoredPage.user_id == current_user.id,
            ).first()
            if page_id
            else None
        )
        display_name = ((pg_final.name if pg_final else None) or hint_name or "").strip() or "Giám sát MXH"

        ratio = float(row.negative_ratio or 0.0)
        if post_id:
            pst_row = (
                db.query(MonitoredPost)
                .join(MonitoredPage, MonitoredPost.page_id == MonitoredPage.id)
                .filter(MonitoredPage.user_id == current_user.id, MonitoredPost.id == post_id)
                .first()
            )
            if pst_row:
                nc = int(pst_row.negative_count or 0)
                tc = int(pst_row.total_comments or 0)
                if nc > neg_count:
                    neg_count = nc
                    total_count = tc
                    ratio = nc / max(1.0, float(tc))

        elif page_id and total_count <= 0:
            latest_post = db.query(MonitoredPost).filter(
                MonitoredPost.page_id == page_id,
            ).order_by(MonitoredPost.created_at.desc()).first()
            if latest_post:
                neg_count = int(latest_post.negative_count or 0)
                total_count = int(latest_post.total_comments or 0)
                ratio = float(latest_post.negative_count or 0) / max(1.0, float(latest_post.total_comments or 1))

        subtype = meta.get("kind") or classify_monitor_alert_subtype(pg_final, post_row_id=post_id)
        summ_pg = build_monitor_hot_summary(days, neg_count, total_count, ratio)

        page_monitor_cards.append(
            {
                "alert_record_id": int(row.id),
                "payload": dict(
                    alert_record_id=int(row.id),
                    alert_type=row.alert_type or "page_monitor_negative",
                    source_type="page_monitor",
                    source_id=page_id,
                    source_name=display_name[:255],
                    page_id=page_id,
                    page_name=display_name[:255],
                    topic_id=None,
                    topic_name=None,
                    severity=row.severity or "MEDIUM",
                    negative_ratio=round(ratio, 4),
                    negative_count=max(0, int(neg_count or 0)),
                    total_count=max(0, int(total_count or 0)),
                    window_days=days,
                    created_at=row.created_at or now,
                    summary_line=summ_pg,
                    post_id=post_id,
                    artifact_url=artifact_url,
                    heat_source_subtype=subtype or "social_monitor",
                ),
            }
        )

    post_ids_preview = sorted(
        {
            int(c["payload"]["post_id"])
            for c in page_monitor_cards
            if isinstance(c["payload"].get("post_id"), int) and c["payload"]["post_id"]
        }
    )
    preview_map = batch_diagnostic_previews(db, current_user.id, post_ids_preview)
    for card in page_monitor_cards:
        pl = card["payload"]
        pid = pl.get("post_id")
        pl["diagnostic_preview"] = preview_map.get(int(pid)) if isinstance(pid, int) and pid else None
        results.append(AlertOut(**pl))

    dismiss_keys = _active_dismiss_key_set(db, current_user.id)
    results = [x for x in results if not _topic_card_is_dismissed(x, dismiss_keys)]

    topic_visible = [x for x in results if (x.source_type or "") != "page_monitor"]
    if getattr(settings, "ALERT_PREVIEW_MODE", False) and not topic_visible:
        pn = _preview_near_miss_alert_out(
            db, current_user, days, eff_min_count, spike_ratio, now
        )
        if pn and not _topic_card_is_dismissed(pn, dismiss_keys):
            results.append(pn)

    results.sort(key=lambda x: x.created_at, reverse=True)
    # Tránh flood UI.
    if len(results) > 80:
        results = results[:80]

    return results


@router.post("/active/dismiss", response_model=AlertDismissOut)
async def dismiss_active_alert(
    body: AlertDismissIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Ẩn thẻ cảnh báo chủ đề (theo cửa sổ ngày) hoặc đánh dấu đã xử lý bản ghi page monitor trong alerts_v2."""
    mode = (body.source_type or "").strip().lower()
    if mode == "page_monitor":
        rid = body.alert_record_id
        if not rid:
            raise HTTPException(status_code=400, detail="Thiếu alert_record_id cho cảnh báo MXH/YT.")
        row = db.query(Alert).filter(Alert.id == int(rid), Alert.user_id == current_user.id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi cảnh báo.")
        row.is_resolved = True
        db.commit()
        return AlertDismissOut(ok=True, mode="resolved_page_monitor")

    if mode != "topic":
        raise HTTPException(status_code=400, detail="source_type phải là topic hoặc page_monitor.")

    if body.topic_id is None or not (body.alert_type or "").strip():
        raise HTTPException(status_code=400, detail="Thiếu topic_id hoặc alert_type.")

    topic = db.query(Topic).filter(Topic.id == int(body.topic_id), Topic.user_id == current_user.id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề.")

    sub = (body.heat_source_subtype or "generic").strip()[:96]
    key = _topic_dismiss_key(int(body.topic_id), sub, str(body.alert_type).strip())[:255]
    days = max(1, min(int(body.window_days or 7), 365))
    expires = datetime.utcnow() + timedelta(days=days)

    now = datetime.utcnow()
    db.query(UserAlertDismissal).filter(
        UserAlertDismissal.user_id == current_user.id,
        UserAlertDismissal.expires_at <= now,
    ).delete(synchronize_session=False)
    db.query(UserAlertDismissal).filter(
        UserAlertDismissal.user_id == current_user.id,
        UserAlertDismissal.dismiss_key == key,
    ).delete(synchronize_session=False)
    db.add(UserAlertDismissal(user_id=current_user.id, dismiss_key=key, expires_at=expires))
    db.commit()
    return AlertDismissOut(ok=True, mode="dismissed_topic")


@router.get("/heat-insight", response_model=HeatAlertInsightOut)
async def heat_alert_insight_endpoint(
    post_id: int = Query(..., ge=1),
    window_days: int = Query(7, ge=1, le=365),
    refresh: bool = Query(False),
    alert_record_id: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Phân tích chẩn đoán vận hành theo comment đã crawl (cache + làm mới).
    """
    out = get_heat_alert_insight(
        db,
        user_id=current_user.id,
        post_id=post_id,
        window_days=window_days,
        refresh=refresh,
        alert_id=alert_record_id,
    )
    if out.status == "error" and out.error_detail:
        raise HTTPException(status_code=404, detail=out.error_detail)
    return out


@router.post("/topics/{topic_id}/advise", response_model=AlertAdviseResponse)
async def get_crisis_advice(
    topic_id: int,
    window_days: int = Query(7, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Kịch bản AI có cấu trúc JSON (tin chủ đề): metrics + chứng cứ từ bài và bình luận crawl."""
    topic = db.query(Topic).filter(Topic.id == topic_id, Topic.user_id == current_user.id).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")

    role = _infer_topic_entity_role(topic)
    official_news = topic_is_news_electronic_only(topic)
    metrics, evidence, sev = _topic_advise_metrics_and_evidence(db, topic, window_days)
    ratio = float(metrics.get("negative_ratio") or 0.0)
    neg = int(metrics.get("negative_count") or 0)
    tot = int(metrics.get("total_count") or 0)
    allow = False if official_news else _allow_press_statement(
        entity_role=role, severity_hint=sev, negative=neg, total=tot, ratio=ratio
    )

    if official_news:
        alert_message = (
            f"Chủ đề báo điện tử «{topic.name}» (từ khóa: {topic.main_keyword or '—'}), cửa sổ {window_days} ngày "
            f"— {metrics['article_total']} tin thu thập; {metrics['comment_total']} BL crawl. "
            f"Chỉ báo KG mạng (nhãn model trên BL): ~{round(ratio * 100.0, 1)}% mẫu gắn 'tiêu cực' ({neg}/{tot}). "
            "Không dùng để kết luận phía báo chủ trương hay rủi ro toàn chủ đề."
        )
        mode = "official_news_topic"
        if role == "market_watch":
            alert_message += " Bối cảnh thêm: tin thị trường/phổ — vẫn không suy luận ‘báo tiêu cực’ từ chỉ số sentiment bài."
    else:
        alert_message = (
            f"Chủ đề «{topic.name}» (từ khóa: {topic.main_keyword or '—'}), cửa sổ {window_days} ngày "
            f"— bài báo âm/tổng: {metrics['article_negative']}/{metrics['article_total']}; "
            f"bình luận crawl âm/tổng: {metrics['comment_negative']}/{metrics['comment_total']}. "
            f"Mẫu dùng cho ngưỡng cảnh báo: âm ~{round(ratio * 100.0, 1)}% ({neg}/{tot})."
        )
        mode = "news_topic"
        if role == "market_watch":
            alert_message += " Ngữ cảnh: giám sát chủ đề thị trường/phổ tin — không mặc định uy tế cho một DN cụ thể trừ khi báo chỉ đích danh chủ thể."

    ctx = {
        "monitoring_mode": mode,
        "subject_label": topic.name,
        "main_keyword": topic.main_keyword or "",
        "entity_role": role,
        "alert_message": alert_message,
        "metrics": metrics,
        "severity_hint": sev,
        "allow_press_statement": allow,
        "evidence_lines": evidence,
    }
    raw = generate_alert_advisory(ctx)
    return AlertAdviseResponse(advisory=AdvisoryPlanOut.model_validate(raw["advisory"]), source=raw["source"])


@router.post("/page-monitor/{page_id}/advise", response_model=AlertAdviseResponse)
async def get_page_monitor_advice(
    page_id: int,
    window_days: int = Query(7, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    page = db.query(MonitoredPage).filter(
        MonitoredPage.id == page_id,
        MonitoredPage.user_id == current_user.id,
    ).first()
    if not page:
        raise HTTPException(status_code=404, detail="Page not found")

    metrics, evidence, sev = _page_monitor_metrics_and_evidence(db, page, window_days)
    ratio = float(metrics.get("negative_ratio") or 0.0)
    neg = int(metrics.get("negative_count") or 0)
    tot = int(metrics.get("total_count") or 0)
    role = "brand_or_page"
    allow = _allow_press_statement(
        entity_role=role, severity_hint=sev, negative=neg, total=tot, ratio=ratio
    )

    pt = (page.page_type or "").lower()
    if pt == "youtube":
        allow = False
    mode = "youtube_channel" if pt == "youtube" else "page_social"
    alert_message = (
        f"Giám sát {'YouTube/kênh' if pt == 'youtube' else 'trang MXH'} «{page.name}»: "
        f"{neg}/{tot} bình luận âm trong mẫu bài (~{metrics.get('posts_in_window_sample')} bài trong cửa sổ {window_days} ngày)."
    )

    ctx = {
        "monitoring_mode": mode,
        "subject_label": page.name,
        "main_keyword": "",
        "entity_role": role,
        "alert_message": alert_message,
        "metrics": metrics,
        "severity_hint": sev,
        "allow_press_statement": allow,
        "evidence_lines": evidence,
    }
    raw = generate_alert_advisory(ctx)
    return AlertAdviseResponse(advisory=AdvisoryPlanOut.model_validate(raw["advisory"]), source=raw["source"])


# ========== In-App Notifications ==========

@router.get("/notifications")
async def list_notifications(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=100),
    unread_only: bool = Query(False),
):
    """Get user notifications."""
    from backend.models import Notification
    q = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        q = q.filter(Notification.is_read == False)
    rows = q.order_by(Notification.created_at.desc()).limit(limit).all()
    return [
        {
            "id": n.id,
            "type": n.notification_type,
            "severity": n.severity,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "topic_id": n.topic_id,
            "created_at": n.created_at.isoformat() if n.created_at else "",
        }
        for n in rows
    ]


@router.get("/notifications/unread-count")
async def unread_notification_count(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    from backend.models import Notification
    count = db.query(func.count(Notification.id)).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False,
    ).scalar() or 0
    return {"count": count}


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    from backend.models import Notification
    n = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id == current_user.id,
    ).first()
    if not n:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    from backend.models import Notification
    db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False,
    ).update({"is_read": True})
    db.commit()
    return {"status": "ok"}
