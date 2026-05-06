"""
Logic cảnh báo theo chủ đề — dùng chung alert scheduler, API readiness, và hook sau crawl.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import Alert, Comment, NewsArticle, Notification, Topic, User
from backend.utils.alert_service import send_alert
from backend.utils.topic_monitoring_scope import topic_is_news_electronic_only

logger = logging.getLogger(__name__)


def alert_effective_min_count(scheduler: bool = False) -> int:
    """scheduler=True: ALERT_PREVIEW_MODE hạ ngưỡng lưu DB; UI list dùng query riêng."""
    base = int(getattr(settings, "ALERT_SCHEDULE_MIN_COUNT", 20) or 20)
    if scheduler and getattr(settings, "ALERT_PREVIEW_MODE", False):
        pv = int(getattr(settings, "ALERT_PREVIEW_MIN_COUNT", 5) or 5)
        return max(3, min(base, pv))
    return max(3, base)


def _notify_ws_alert(user_id: int, title: str) -> None:
    try:
        from backend.api.ws_events import send_ws_sync

        send_ws_sync(
            user_id,
            {"type": "alert_created", "title": title[:200], "ts": datetime.utcnow().isoformat() + "Z"},
        )
    except Exception:
        pass


def evaluate_topic_alerts(
    db: Session,
    user: User,
    *,
    days: int,
    min_count: int,
    spike_ratio: float,
    persist: bool = True,
    log_reasons: bool = False,
) -> tuple[int, list[dict[str, Any]]]:
    """
    Duyệt chủ đề của user; nếu persist=True và vượt ngưỡng thì INSERT Alert + Notification.
    Trả về (số_chủ_đề_đã_tạo_mới, diagnostics mỗi topic).
    """
    now = datetime.utcnow()
    start_date = now - timedelta(days=days)
    prev_start = start_date - timedelta(days=days)
    alerted = 0
    diagnostics: list[dict[str, Any]] = []

    topics = (
        db.query(Topic)
        .filter(
            Topic.user_id == user.id,
            Topic.is_active == True,  # noqa: E712
        )
        .all()
    )

    def _recent_topic_alert(tid: int) -> Alert | None:
        return (
            db.query(Alert)
            .filter(
                Alert.topic_id == tid,
                Alert.is_resolved == False,  # noqa: E712
                Alert.created_at >= now - timedelta(hours=1),
            )
            .first()
        )

    for topic in topics:
        entry: dict[str, Any] = {
            "topic_id": topic.id,
            "topic_name": topic.name,
            "silence_reason": None,
            "branch": None,
            "metrics": {},
            "persisted_alert": False,
        }
        threshold = float(topic.negative_threshold or 0.3)
        thresh_pct = round(threshold * 100.0, 1)

        if topic_is_news_electronic_only(topic):
            cb = (
                db.query(Comment)
                .join(NewsArticle, Comment.news_article_id == NewsArticle.id)
                .filter(
                    NewsArticle.topic_id == topic.id,
                    Comment.created_at >= start_date,
                )
            )
            ct = cb.with_entities(func.count(Comment.id)).scalar() or 0
            cn = cb.filter(Comment.sentiment == "negative").with_entities(func.count(Comment.id)).scalar() or 0
            c_ratio = (cn / ct) if ct else 0.0

            ab = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= start_date,
            )
            a_tot = ab.with_entities(func.count(NewsArticle.id)).scalar() or 0
            a_neg = (
                ab.filter(NewsArticle.sentiment == "negative")
                .with_entities(func.count(NewsArticle.id))
                .scalar()
                or 0
            )
            a_ratio = (a_neg / a_tot) if a_tot else 0.0
            prev_ab = db.query(NewsArticle).filter(
                NewsArticle.topic_id == topic.id,
                NewsArticle.created_at >= prev_start,
                NewsArticle.created_at < start_date,
            )
            prev_a_neg = (
                prev_ab.filter(NewsArticle.sentiment == "negative")
                .with_entities(func.count(NewsArticle.id))
                .scalar()
                or 0
            )
            article_spike = prev_a_neg > 0 and a_neg / prev_a_neg >= spike_ratio

            art_min = max(3, int(getattr(settings, "ALERT_NEWS_ONLY_ARTICLE_FALLBACK_MIN", 5) or 5))
            comment_trigger = ct >= min_count and c_ratio >= threshold
            # Fallback tin chỉ khi chưa đủ BL: nếu đã đủ mẫu BL, không lấy tin thay KPI KG mạng
            article_trigger = (
                ct < min_count and a_tot >= art_min and (a_ratio >= threshold or article_spike)
            )

            entry["branch"] = "news_electronic"
            entry["metrics"] = {
                "comment_total": ct,
                "comment_negative": cn,
                "comment_ratio": c_ratio,
                "article_total": a_tot,
                "article_negative": a_neg,
                "article_ratio": a_ratio,
                "article_spike": article_spike,
                "article_min_for_fallback": art_min,
                "comment_min_for_alert": min_count,
                "threshold": threshold,
            }

            if not comment_trigger and not article_trigger:
                if ct >= min_count:
                    entry["silence_reason"] = (
                        f"Chỉ báo điện tử — đã đủ BL ({ct}), tỉ lệ KG mạng nhãn tiêu cực {c_ratio:.1%} "
                        f"chưa vượt ngưỡng ~{thresh_pct}% (fallback tin chỉ áp khi BL < {min_count})."
                    )
                else:
                    entry["silence_reason"] = (
                        f"Chỉ báo điện tử — BL {ct}/{min_count} mẫu; "
                        f"tin fallback cần ≥{art_min} bài trong cửa sổ (hiện {a_tot}). "
                        f"Tỉ lệ tin âm {a_ratio:.1%}; spike tin={'có' if article_spike else 'không'}; "
                        f"ngưỡng chủ đề ~{thresh_pct}%."
                    )
                diagnostics.append(entry)
                if log_reasons:
                    logger.debug("[alerts] topic=%s silence=%s", topic.id, entry["silence_reason"])
                continue

            if _recent_topic_alert(topic.id):
                entry["silence_reason"] = "cooldown_duplicate (đã có cảnh báo chưa resolve trong ~1 giờ)"
                diagnostics.append(entry)
                continue

            if not persist:
                entry["would_fire"] = True
                diagnostics.append(entry)
                continue

            if comment_trigger:
                use_ratio = c_ratio
                neg_ct = cn
                tot_ct = ct
                if use_ratio >= max(0.6, threshold * 1.5) or cn >= 20:
                    severity = "HIGH"
                elif use_ratio >= threshold:
                    severity = "MEDIUM"
                else:
                    severity = "LOW"
                alert_type_eff = "comments_ratio"
                title = f"Theo dõi thảo luận chủ đề báo: {topic.name}"
                body = (
                    f"Người dùng: {user.email}\n"
                    f"Chủ đề (chỉ báo điện tử): {topic.name}\n"
                    f"Bình luận crawl: {ct}\n"
                    f"Mẫu gán nhãn model ‘tiêu cực’: {cn}\n"
                    f"Tỷ lệ trên BL: {use_ratio:.2%} (chỉ mô tả KG mạng — không kết luận báo chính thống)\n"
                    f"Khoảng thời gian: {days} ngày\n"
                )
                notif_title = f"Chủ đề báo — BL: {topic.name}"
                notif_msg = (
                    f"~{round(use_ratio * 100, 1)}% mẫu BL nhãn tiêu cực (model) — {cn}/{ct} trong {days} ngày."
                )
            else:
                use_ratio = a_ratio if a_ratio >= threshold else (a_neg / max(1, a_tot))
                neg_ct = a_neg
                tot_ct = a_tot
                if use_ratio >= max(0.6, threshold * 1.5) or a_neg >= 20:
                    severity = "HIGH"
                elif use_ratio >= threshold or article_spike:
                    severity = "MEDIUM"
                else:
                    severity = "LOW"
                alert_type_eff = "news_article_fallback"
                title = f"Chỉ báo tin (thiếu BL crawl): {topic.name}"
                body = (
                    f"Người dùng: {user.email}\n"
                    f"Chủ đề chỉ báo điện tử: {topic.name}\n"
                    f"Lưu ý: không đủ/ không có bình luận crawl trong {days} ngày để chỉ báo KG mạng ({ct} mẫu BL).\n"
                    f"Chỉ báo tạm thời từ nhãn sentiment trên các tin crawl: "
                    f"{a_neg}/{a_tot} (~{use_ratio:.1%}); spike tin={'có' if article_spike else 'không'}.\n"
                    f"Cần crawl BL (API báo/thủ công) để Cảnh báo phản ánh thảo luận online đúng nghĩa.\n"
                )
                notif_title = f"Chủ đề báo — chỉ báo tin: {topic.name}"
                notif_msg = (
                    f"{a_neg}/{a_tot} tin ~{round(use_ratio * 100.0, 1)}% âm trong {days} ngày; BL crawl {ct}. "
                    f"Đây chỉ báo từ bài báo."
                )

            send_alert(f"[Reputa] {title}", body, channel="both")
            db.add(
                Alert(
                    user_id=user.id,
                    topic_id=topic.id,
                    alert_type=alert_type_eff,
                    severity=severity,
                    message=body,
                    negative_ratio=round(float(use_ratio), 4),
                )
            )
            db.add(
                Notification(
                    user_id=user.id,
                    topic_id=topic.id,
                    notification_type="alert",
                    severity="high" if float(use_ratio) > threshold else "warning",
                    title=notif_title,
                    message=notif_msg,
                )
            )
            db.commit()
            alerted += 1
            entry["persisted_alert"] = True
            _notify_ws_alert(user.id, notif_title)
            diagnostics.append(entry)
            continue

        base = db.query(NewsArticle).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.created_at >= start_date,
        )
        total = base.with_entities(func.count(NewsArticle.id)).scalar() or 0
        negative = (
            base.filter(NewsArticle.sentiment == "negative")
            .with_entities(func.count(NewsArticle.id))
            .scalar()
            or 0
        )
        ratio = (negative / total) if total else 0.0

        prev_base = db.query(NewsArticle).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.created_at >= prev_start,
            NewsArticle.created_at < start_date,
        )
        prev_negative = (
            prev_base.filter(NewsArticle.sentiment == "negative")
            .with_entities(func.count(NewsArticle.id))
            .scalar()
            or 0
        )

        spike = prev_negative > 0 and negative / prev_negative >= spike_ratio
        triggered = total >= min_count and (ratio >= threshold or spike)
        entry["branch"] = "news_articles"
        entry["metrics"] = {
            "article_total": total,
            "article_negative": negative,
            "ratio": ratio,
            "threshold": threshold,
            "spike": spike,
            "prev_negative": prev_negative,
        }

        if not triggered:
            if total < min_count:
                entry["silence_reason"] = (
                    f"Ít tin crawl ({total}/{min_count} tối thiểu trong {days} ngày); "
                    f"cần thêm dữ liệu hoặc hạ ngưỡng min_count."
                )
            elif ratio < threshold and not spike:
                entry["silence_reason"] = (
                    f"Tỉ lệ bài tiêu cực {ratio:.1%} < ngưỡng {thresh_pct}% và không có spike phát hiện."
                )
            elif not spike:
                entry["silence_reason"] = "Chưa vượt ngưỡng tỉ lệ hoặc điều kiện spike."
            else:
                entry["silence_reason"] = "Không đủ điều kiện (kiểm tra min_count)."
            diagnostics.append(entry)
            if log_reasons:
                logger.debug("[alerts] topic=%s silence=%s", topic.id, entry["silence_reason"])
            continue

        if _recent_topic_alert(topic.id):
            entry["silence_reason"] = "cooldown_duplicate (đã có cảnh báo chưa resolve trong ~1 giờ)"
            diagnostics.append(entry)
            continue

        if not persist:
            entry["would_fire"] = True
            diagnostics.append(entry)
            continue

        if ratio >= max(0.6, threshold * 1.5) or negative >= 20:
            severity = "HIGH"
        elif ratio >= threshold:
            severity = "MEDIUM"
        else:
            severity = "LOW"

        title = f"Cảnh báo rủi ro: {topic.name}"
        body = (
            f"Người dùng: {user.email}\n"
            f"Chủ đề: {topic.name}\n"
            f"Tổng tin: {total}\n"
            f"Tiêu cực: {negative}\n"
            f"Tỷ lệ tiêu cực: {ratio:.2%}\n"
            f"Khoảng thời gian: {days} ngày\n"
        )
        send_alert(f"[Reputa] {title}", body, channel="both")

        alert_type = "ratio" if ratio >= threshold else "spike"
        db.add(
            Alert(
                user_id=user.id,
                topic_id=topic.id,
                alert_type=alert_type,
                severity=severity,
                message=body,
                negative_ratio=round(ratio, 4),
            )
        )
        db.add(
            Notification(
                user_id=user.id,
                topic_id=topic.id,
                notification_type="alert",
                severity="high" if ratio > threshold else "warning",
                title=f"Cảnh báo: {topic.name}",
                message=f"Tỷ lệ tiêu cực đạt {round(ratio * 100, 1)}% (ngưỡng: {thresh_pct}%)",
            )
        )
        db.commit()
        alerted += 1
        entry["persisted_alert"] = True
        _notify_ws_alert(user.id, f"Cảnh báo: {topic.name}")
        diagnostics.append(entry)

    return alerted, diagnostics


def run_topic_evaluation_for_user_id(db: Session, user_id: int, *, persist: bool = True) -> tuple[int, list[dict[str, Any]]]:
    """Gọi sau crawl page monitor hoặc /alerts/evaluate-now."""
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()  # noqa: E712
    if not user:
        return 0, []
    mc = alert_effective_min_count(scheduler=True)
    days = int(getattr(settings, "ALERT_SCHEDULE_DAYS", 7) or 7)
    spike = float(getattr(settings, "ALERT_SCHEDULE_SPIKE_RATIO", 1.5) or 1.5)
    return evaluate_topic_alerts(
        db,
        user,
        days=days,
        min_count=mc,
        spike_ratio=spike,
        persist=persist,
        log_reasons=False,
    )


def internal_alert_health_snapshot() -> dict[str, Any]:
    """Không chứa dữ liệu user cụ thể — chỉ hạ tầng (cho /health hoặc nội bộ)."""
    bg = bool(getattr(settings, "REPUTA_BACKGROUND_JOBS", True))
    return {
        "background_jobs_enabled": bg,
        "alert_scheduler_enabled": bool(bg and settings.ALERT_SCHEDULE_ENABLED),
        "alert_schedule_minutes": max(settings.ALERT_SCHEDULE_MINUTES, 5),
        "effective_min_count_scheduler": alert_effective_min_count(scheduler=True),
        "alert_preview_mode": bool(getattr(settings, "ALERT_PREVIEW_MODE", False)),
        "scheduler_min_count_config": int(getattr(settings, "ALERT_SCHEDULE_MIN_COUNT", 20) or 20),
        "news_only_article_fallback_min": int(getattr(settings, "ALERT_NEWS_ONLY_ARTICLE_FALLBACK_MIN", 5) or 5),
        "hint": (
            "Nếu REPUTA_BACKGROUND_JOBS=false hoặc ALERT_SCHEDULE_ENABLED=false, cron chủ đề không chạy; "
            "dùng POST /api/v1/alerts/evaluate-now sau crawl."
        ),
    }
