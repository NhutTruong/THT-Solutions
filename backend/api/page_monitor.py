"""
Page Monitor API — CRUD for monitored Facebook Pages/Groups/Shops
and endpoints for viewing posts, comments, stats, and manual refresh.
"""
import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func as sa_func, cast, Date
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import OperationalError

from backend.auth import get_current_active_user
from backend.config import settings
from backend.database import get_db
from backend.models import MonitoredPage, MonitoredPost, PageComment, User
from backend.schemas import (
    MonitoredPageCreate, MonitoredPageUpdate, MonitoredPageOut,
    MonitoredPostOut, PageCommentOut, PostDetailOut, PageStatsOut,
)
from backend.services.page_monitor_service import (
    add_page,
    scan_page_for_new_posts,
    cleanup_old_data,
    get_page_aggregate_stats,
    check_and_alert,
    build_post_action_recommendation,
    sanitize_fb_display_text,
    assess_post_trend_with_content,
    backfill_comments_for_monitored_post,
    repair_monitored_posts_for_page,
    _set_page_scan_state,
    _detect_monitor_platform,
    build_youtube_owner_insight,
    _youtube_monitor_comment_target,
    _youtube_comment_order,
)
from backend.services.page_monitor_runtime import is_auto_crawl_paused, set_auto_crawl_paused
from backend.services.page_monitor_scheduler import (
    trigger_page_monitor_cycle_async,
    get_page_monitor_cycle_status,
)
from backend.services.db_write_lock import is_background_write_locked, get_background_write_lock_status
from backend.services.db_write_lock import acquire_background_write_lock, release_background_write_lock
from backend.services.facebook_graph_service import is_facebook_graph_configured
from backend.services.youtube_service import is_youtube_configured, get_video_details
from backend.services.ai_insight_service import draft_reply
from backend.services.llm_service import generate_reply_draft, generate_page_monitor_insights_pack

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/monitor", tags=["Page Monitor"])
AUTO_REPAIR_MARKER = "[AUTO_REPAIR:"


class ReplyDraftRequest(BaseModel):
    text: Optional[str] = None
    tone: str = "professional"


def _target_posts() -> int:
    return max(5, min(50, int(getattr(settings, "PAGE_MONITOR_TARGET_POSTS", 50) or 50)))


def _target_comments() -> int:
    return max(10, int(getattr(settings, "PAGE_MONITOR_TARGET_COMMENTS", 10) or 10))


def _default_monitor_interval() -> int:
    return max(2, min(30, int(getattr(settings, "PAGE_MONITOR_DEFAULT_INTERVAL_MINUTES", 3) or 3)))


def _normalize_monitor_interval(raw: Optional[int]) -> int:
    if raw is None:
        return _default_monitor_interval()
    return max(2, min(30, int(raw)))


def _spawn_scan_thread(target, *args) -> None:
    """Chạy crawl trong thread — không chặn event loop Uvicorn (web vẫn phản hồi)."""
    t = threading.Thread(target=target, args=args, daemon=True, name="page-monitor-scan")
    t.start()


def _acquire_writer_for_first_run(page_id: int, max_wait_seconds: float | None = None) -> bool:
    """
    First-run cần đợi khóa writer lâu hơn refresh thường — tránh writer_busy ngay khi autopilot giữ lock.
    Thử lặp acquire ngắn (blocking) + sleep nhẹ cho tới max_wait_seconds.
    """
    max_wait = float(
        max_wait_seconds
        if max_wait_seconds is not None
        else getattr(settings, "PAGE_MONITOR_FIRST_RUN_LOCK_WAIT_SECONDS", 90) or 90
    )
    max_wait = max(15.0, min(180.0, max_wait))
    deadline = time.monotonic() + max_wait
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        slice_wait = min(25.0, max(3.0, deadline - time.monotonic()))
        if slice_wait <= 0:
            break
        if acquire_background_write_lock(
            blocking=True,
            timeout=slice_wait,
            owner=f"page_initial_scan:{page_id}",
        ):
            logger.info("[first_run] acquired writer lock page_id=%s attempt=%s", page_id, attempt)
            return True
        time.sleep(1.25)
    logger.warning("[first_run] writer lock not acquired page_id=%s after %.0fs", page_id, max_wait)
    return False


def _background_initial_scan(page_id: int) -> None:
    """Quét bài lần đầu sau khi thêm trang — session riêng."""
    from backend.database import SessionLocal

    db = SessionLocal()
    lock_acquired = False
    t0 = time.monotonic()
    try:
        page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if not page or not page.is_active:
            return
        lock_acquired = _acquire_writer_for_first_run(page_id)
        if not lock_acquired:
            _set_page_scan_state(
                db,
                page,
                "partial",
                "Không chiếm được crawler trong thời gian chờ first-run (~90s). Hệ thống khác có thể đang ghi DB. "
                "Hãy bấm « Quét ngay » sau vài giây; scheduler vẫn sẽ thử lại theo chu kỳ.",
                found_count=0,
                finished=True,
                error_code="writer_busy",
                health_status="degraded",
                commit=True,
            )
            return
        budget = int(getattr(settings, "PAGE_MONITOR_INITIAL_SCAN_BUDGET_SECONDS", 120) or 120)
        fr_seconds = int(getattr(settings, "PAGE_MONITOR_FIRST_RUN_SCAN_SECONDS", 120) or 120)
        scan_cap = max(60, min(150, max(budget, fr_seconds)))
        deadline = time.monotonic() + scan_cap
        init_target = max(2, min(10, int(getattr(settings, "PAGE_MONITOR_INITIAL_TARGET_POSTS", 5) or 5)))
        platform_guess = (page.page_type or page.url or "").lower()
        new_posts = scan_page_for_new_posts(
            db,
            page,
            scan_deadline=deadline,
            target_posts=init_target,
            quick_mode=True,
            first_run=True,
        )
        # Quick first-run chỉ lưu URL + snippet; dùng phần thời gian còn lại để crawl đủ nội dung và BL (giống crawl đầy đủ).
        enrich_slack = 4.0
        plat = _detect_monitor_platform(page.url)
        if (
            new_posts
            and plat == "facebook"
            and time.monotonic() < deadline - enrich_slack
        ):
            post_ids = [int(p.id) for p in new_posts if getattr(p, "id", None)]
            rate = max(
                1.2,
                min(3.5, float(getattr(settings, "PAGE_MONITOR_RATE_LIMIT_SECONDS", 2) or 2)),
            )
            enriched_posts = 0
            new_comments = 0
            for pid in post_ids:
                if time.monotonic() >= deadline - enrich_slack:
                    break
                row = db.query(MonitoredPost).filter(MonitoredPost.id == pid).first()
                if not row or (row.platform or "").lower() not in ("facebook", ""):
                    continue
                pu = (row.post_url or "").lower()
                if pu and "facebook.com" not in pu and "fb.com" not in pu:
                    continue
                try:
                    before_txt = (row.content_text or "").strip()
                    before_c = int(row.total_comments or 0)
                    added = backfill_comments_for_monitored_post(db, row)
                    db.commit()
                    new_comments += max(0, int(added or 0))
                    db.refresh(row)
                    after_txt = (row.content_text or "").strip()
                    after_c = int(row.total_comments or 0)
                    if after_c > before_c or (len(after_txt) > len(before_txt) + 20):
                        enriched_posts += 1
                except Exception as bf_exc:
                    logger.warning(
                        "[first_run] backfill post_id=%s page_id=%s: %s",
                        pid,
                        page_id,
                        bf_exc,
                    )
                    try:
                        db.rollback()
                    except Exception:
                        pass
                time.sleep(rate)
            if enriched_posts or new_comments:
                pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
                if pg:
                    prev = (pg.scan_message or "").strip()
                    addon = (
                        f" First-run đã bổ sung nội dung/BL cho {enriched_posts} bài"
                        f" (+{new_comments} bình luận mới)."
                    )
                    pg.scan_message = (prev + addon)[:1000]
                    db.commit()
            logger.info(
                "[first_run] enrich page_id=%s posts_tried=%s enriched=%s new_comments=%s remaining_budget_s=%.1f",
                page_id,
                len(post_ids),
                enriched_posts,
                new_comments,
                max(0.0, deadline - time.monotonic()),
            )
        elapsed = time.monotonic() - t0
        logger.info(
            "[first_run] page_id=%s platform_hint=%s items_saved=%s duration_s=%.1f scan_cap_s=%s target=%s",
            page_id,
            platform_guess[:40],
            len(new_posts),
            elapsed,
            scan_cap,
            init_target,
        )
        page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if page:
            for post in new_posts:
                if post.id:
                    check_and_alert(page.id, post.id)
            try:
                from backend.services.topic_alert_engine import run_topic_evaluation_for_user_id

                run_topic_evaluation_for_user_id(db, page.user_id)
            except Exception:
                pass
    except Exception as e:
        logger.exception("Background initial scan failed for page_id=%s: %s", page_id, e)
        try:
            db.rollback()
            page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if page:
                _set_page_scan_state(
                    db,
                    page,
                    "failed",
                    f"Crawl lỗi ngoài dự kiến: {str(e)[:220]}",
                    found_count=0,
                    finished=True,
                    commit=True,
                )
        except Exception:
            pass
    finally:
        if lock_acquired:
            release_background_write_lock()
        db.close()


def _background_refresh_scan(page_id: int, user_id: int) -> None:
    """Quét thủ công — chạy nền, không giữ request HTTP."""
    from backend.database import SessionLocal

    db = SessionLocal()
    lock_acquired = False
    try:
        page = db.query(MonitoredPage).filter(
            MonitoredPage.id == page_id,
            MonitoredPage.user_id == user_id,
        ).first()
        if not page:
            return
        lock_acquired = acquire_background_write_lock(blocking=True, timeout=10, owner=f"page_refresh_scan:{page_id}")
        if not lock_acquired:
            _set_page_scan_state(
                db,
                page,
                "pending",
                "Crawler đang bận với job khác. Yêu cầu quét lại đã được ghi nhận; hãy thử lại sau vài giây nếu cần gấp.",
                found_count=0,
                error_code="writer_busy",
                health_status="degraded",
                commit=True,
            )
            return
        budget = getattr(settings, "PAGE_MONITOR_SCAN_BUDGET_SECONDS", 180)
        deadline = time.monotonic() + max(30, min(120, int(budget)))
        new_posts = scan_page_for_new_posts(db, page, scan_deadline=deadline)
        page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if page:
            for post in new_posts:
                if post.id:
                    check_and_alert(page.id, post.id)
            try:
                from backend.services.topic_alert_engine import run_topic_evaluation_for_user_id

                run_topic_evaluation_for_user_id(db, user_id)
            except Exception:
                pass
        logger.info("Refresh scan done page_id=%s new_posts=%s", page_id, len(new_posts))
    except Exception as e:
        logger.exception("Background refresh failed page_id=%s: %s", page_id, e)
        try:
            db.rollback()
            page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if page:
                _set_page_scan_state(
                    db,
                    page,
                    "failed",
                    f"Quét lại lỗi ngoài dự kiến: {str(e)[:220]}",
                    found_count=0,
                    finished=True,
                    commit=True,
                )
        except Exception:
            pass
    finally:
        if lock_acquired:
            release_background_write_lock()
        db.close()


def _background_repair_scan(page_id: int, user_id: int, max_posts: int) -> None:
    """Sửa dữ liệu bài rỗng/thiếu comment ở chế độ nền."""
    from backend.database import SessionLocal

    db = SessionLocal()
    lock_acquired = False
    try:
        page = db.query(MonitoredPage).filter(
            MonitoredPage.id == page_id,
            MonitoredPage.user_id == user_id,
        ).first()
        if not page:
            return
        lock_acquired = acquire_background_write_lock(blocking=True, timeout=8, owner=f"page_repair_scan:{page_id}")
        if not lock_acquired:
            _set_page_scan_state(
                db,
                page,
                "partial",
                "Crawler đang bận nên chưa thể repair dữ liệu. Dữ liệu hiện có vẫn được giữ nguyên.",
                error_code="writer_busy",
                health_status="degraded",
                commit=True,
            )
            return
        result = repair_monitored_posts_for_page(
            db=db,
            page=page,
            max_posts=max_posts,
            min_comments=_target_comments(),
        )
        logger.info("Repair scan done page_id=%s result=%s", page_id, result)
    except Exception as e:
        logger.exception("Background repair failed page_id=%s: %s", page_id, e)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        if lock_acquired:
            release_background_write_lock()
        db.close()


def _is_link_heavy_comment_text(text: str) -> bool:
    """UI-only: hide ad/tracking blobs, not normal FB comments (profile + fbcdn image is common)."""
    t = (text or "").strip()
    if not t:
        return True
    low = t.lower()
    urls = re.findall(r"https?://\S+", t, flags=re.I)
    n = len(urls)
    if n == 0:
        return False
    if re.search(r"(s\.shopee\.vn|shopee\.vn|lazada\.|tiktok\.com|doubleclick)", low):
        return True
    url_chars = sum(len(u) for u in urls)
    ratio = url_chars / max(len(t), 1)
    if n >= 4 or (n >= 3 and ratio > 0.42):
        return True
    if n >= 2 and (ratio > 0.55 or len(t) > 500):
        return True
    if n == 1 and ratio > 0.75 and len(t) > 180:
        return True
    if re.search(r"(utm_source=|utm_medium=|utm_campaign=|fbclid=|gclid=)", low) and len(t) > 120:
        return True
    return False


def _parse_auto_repair_enabled(description: Optional[str]) -> bool:
    desc = (description or "").strip()
    if AUTO_REPAIR_MARKER not in desc:
        return bool(getattr(settings, "PAGE_MONITOR_AUTO_REPAIR_ENABLED", True))
    try:
        raw = desc.split(AUTO_REPAIR_MARKER, 1)[1].split("]", 1)[0].strip().lower()
    except Exception:
        return bool(getattr(settings, "PAGE_MONITOR_AUTO_REPAIR_ENABLED", True))
    return raw in {"1", "true", "yes", "on"}


def _set_auto_repair_enabled_in_description(description: Optional[str], enabled: bool) -> str:
    desc = (description or "").strip()
    if AUTO_REPAIR_MARKER in desc:
        pre = desc.split(AUTO_REPAIR_MARKER, 1)[0].rstrip()
        post = desc.split(AUTO_REPAIR_MARKER, 1)[1]
        post_tail = ""
        if "]" in post:
            post_tail = post.split("]", 1)[1].strip()
        merged = pre.strip()
        if post_tail:
            merged = f"{merged} {post_tail}".strip()
        desc = merged
    marker = f"{AUTO_REPAIR_MARKER}{'1' if enabled else '0'}]"
    return f"{desc} {marker}".strip() if desc else marker


def _post_data_quality_status(post: MonitoredPost) -> str:
    """Đánh giá nhanh chất lượng dữ liệu của 1 bài để hiển thị badge trên UI."""
    content = (getattr(post, "content_text", None) or "").strip().lower()
    min_comments = _target_comments()

    missing_content = (
        not content
        or len(content) < 20
        or "nội dung bài viết chưa trích xuất được" in content
        or content in {"(không có nội dung)", "không có nội dung"}
    )
    total_comments = int(getattr(post, "total_comments", 0) or 0)
    missing_comments = total_comments < min_comments

    if missing_content:
        return "missing_content"
    if missing_comments:
        last_scan = getattr(post, "last_comment_scan_at", None)
        created = getattr(post, "created_at", None)
        if last_scan and created and last_scan > created + timedelta(seconds=30):
            return "repaired"
        return "missing_comments"
    last_scan = getattr(post, "last_comment_scan_at", None)
    created = getattr(post, "created_at", None)
    if last_scan and created and last_scan > created + timedelta(seconds=30):
        return "repaired"
    return "ok"


def _resolve_storage_state_status() -> dict[str, Any]:
    raw = (getattr(settings, "FACEBOOK_STORAGE_STATE", "") or "").strip()
    if not raw:
        return {"configured": False, "path": "", "exists": False, "size_bytes": 0}
    p = Path(raw).expanduser()
    if not p.is_absolute():
        repo_root = Path(__file__).resolve().parents[2]
        candidate = repo_root / p
        if candidate.exists():
            p = candidate
    exists = p.exists() and p.is_file()
    size_bytes = 0
    cookie_count = 0
    has_c_user = False
    has_xs = False
    parse_error = ""
    if exists:
        try:
            size_bytes = int(p.stat().st_size or 0)
        except Exception:
            size_bytes = 0
        try:
            import json as _json
            raw = _json.loads(p.read_text(encoding="utf-8"))
            cookies = raw.get("cookies") if isinstance(raw, dict) else []
            if isinstance(cookies, list):
                cookie_count = len(cookies)
                names = {str((c or {}).get("name") or "").strip().lower() for c in cookies if isinstance(c, dict)}
                has_c_user = "c_user" in names
                has_xs = "xs" in names
        except Exception as exc:
            parse_error = str(exc)
    return {
        "configured": True,
        "path": str(p),
        "exists": exists,
        "size_bytes": size_bytes,
        "cookie_count": cookie_count,
        "has_c_user": has_c_user,
        "has_xs": has_xs,
        "status": "ok" if (exists and has_c_user and has_xs) else ("partial" if exists else "missing"),
        "parse_error": parse_error,
    }


def _inspect_cookie_status() -> dict[str, Any]:
    raw = (getattr(settings, "FACEBOOK_COOKIE", "") or "").strip()
    if not raw:
        return {
            "configured": False,
            "length": 0,
            "has_c_user": False,
            "has_xs": False,
            "has_datr": False,
            "status": "missing",
            "hint": "Không cấu hình cookie. Hệ thống vẫn crawl theo luồng public/background.",
        }
    keys: set[str] = set()
    for part in raw.split(";"):
        token = (part or "").strip()
        if "=" not in token:
            continue
        key = token.split("=", 1)[0].strip().lower()
        if key:
            keys.add(key)
    has_c_user = "c_user" in keys
    has_xs = "xs" in keys
    has_datr = "datr" in keys
    looks_valid = has_c_user and has_xs
    return {
        "configured": True,
        "length": len(raw),
        "has_c_user": has_c_user,
        "has_xs": has_xs,
        "has_datr": has_datr,
        "status": "ok" if looks_valid else "partial",
        "hint": (
            "Cookie đủ trường cơ bản (không bắt buộc cho luồng monitor hiện tại)."
            if looks_valid
            else "Cookie thiếu c_user/xs (có thể bỏ qua nếu không dùng luồng cookie)."
        ),
    }


# ---------------------------------------------------------------------------
# Scheduler — tạm dừng quét tự động (không chặn «Quét ngay»)
# ---------------------------------------------------------------------------

@router.get("/scheduler/status")
async def monitor_scheduler_status(
    current_user: User = Depends(get_current_active_user),
):
    return {"auto_crawl_paused": is_auto_crawl_paused()}


@router.get("/crawler/health")
async def monitor_crawler_health(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    cookie = _inspect_cookie_status()
    storage = _resolve_storage_state_status()
    pages_active = (
        db.query(sa_func.count(MonitoredPage.id))
        .filter(MonitoredPage.user_id == current_user.id, MonitoredPage.is_active == True)  # noqa: E712
        .scalar()
        or 0
    )
    graph_ok = is_facebook_graph_configured()
    yt_ok = is_youtube_configured()
    return {
        "scheduler": {
            "auto_crawl_paused": is_auto_crawl_paused(),
            "enabled": bool(getattr(settings, "PAGE_MONITOR_ENABLED", True)),
            "tick_minutes": int(getattr(settings, "PAGE_MONITOR_TICK_MINUTES", 2) or 2),
            "writer_lock_active": is_background_write_locked(),
            "writer_lock": get_background_write_lock_status(),
            "last_cycle": get_page_monitor_cycle_status(),
        },
        "targets": {
            "target_posts": _target_posts(),
            "target_comments": _target_comments(),
        },
        "facebook_graph_api": {
            "configured": graph_ok,
            "hint_vi": (
                "Đã có token Graph — Page của bạn sẽ ưu tiên feed + comment qua API (ổn định)."
                if graph_ok
                else "Fanpage (vd. htxnuoilon): khuyến nghị FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN + FACEBOOK_GRAPH_ALLOWED_SLUGS=htxnuoilon trong backend/.env — xem backend/README_ENV.md."
            ),
        },
        "youtube_data_api_v3": {
            "configured": yt_ok,
            "docs_url": "https://developers.google.com/youtube/v3",
            "hint_vi": (
                "Đã có YOUTUBE_API_KEY — giám sát kênh qua API chính thức (mô tả + bình luận, phù hợp minh chứng đề tài)."
                if yt_ok
                else "Luồng YouTube ổn định cần YOUTUBE_API_KEY + bật YouTube Data API v3 trên Google Cloud — xem backend/README_ENV.md."
            ),
        },
        "facebook_auth": {
            "cookie": cookie,
            "storage_state": storage,
            "mode_hint": (
                "Graph API đã cấu hình — fanpage của token được đồng bộ chủ động; cookie là tùy chọn bổ sung."
                if graph_ok
                else "Chưa có Graph API — monitor Facebook dựa Crawl4AI/cookie/playwright (dễ gặp login wall)."
            ),
        },
        "scope": {
            "active_pages": int(pages_active),
        },
    }


@router.post("/scheduler/pause")
async def monitor_scheduler_pause(
    current_user: User = Depends(get_current_active_user),
):
    set_auto_crawl_paused(True)
    return {
        "auto_crawl_paused": True,
        "detail": "Đã tạm dừng quét tự động theo chu kỳ. Bạn vẫn có thể bấm «Quét ngay» trên từng trang.",
    }


@router.post("/scheduler/resume")
async def monitor_scheduler_resume(
    current_user: User = Depends(get_current_active_user),
):
    set_auto_crawl_paused(False)
    return {"auto_crawl_paused": False, "detail": "Đã bật lại quét tự động."}


@router.post("/scheduler/run-now")
async def monitor_scheduler_run_now(
    current_user: User = Depends(get_current_active_user),
):
    started = trigger_page_monitor_cycle_async()
    if not started:
        return {
            "started": False,
            "detail": "Một chu kỳ quét đang chạy, vui lòng chờ thêm ít phút.",
        }
    return {
        "started": True,
        "detail": "Đã kích hoạt quét tự động ngay lập tức ở chế độ nền.",
    }


# ---------------------------------------------------------------------------
# Pages CRUD
# ---------------------------------------------------------------------------

@router.post("/pages", response_model=MonitoredPageOut)
async def create_monitored_page(
    payload: MonitoredPageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Thêm fanpage/nhóm. Lưu DB ngay; quét bài trong thread (không chặn web)."""
    try:
        page = add_page(
            db=db,
            user_id=current_user.id,
            url=payload.url,
            page_type=payload.page_type or "auto",
            interval_minutes=_normalize_monitor_interval(payload.monitor_interval_minutes),
            retention_days=payload.retention_days or 30,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error adding page: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi khi thêm trang: {e}")

    _spawn_scan_thread(_background_initial_scan, page.id)

    db.refresh(page)
    stats = get_page_aggregate_stats(db, page.id)
    return _page_to_out(page, stats)


@router.get("/pages", response_model=list[MonitoredPageOut])
async def list_monitored_pages(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """List all monitored pages for the current user."""
    pages = db.query(MonitoredPage).filter(
        MonitoredPage.user_id == current_user.id,
    ).order_by(MonitoredPage.created_at.desc()).all()

    result = []
    for page in pages:
        stats = get_page_aggregate_stats(db, page.id)
        result.append(_page_to_out(page, stats))
    return result


@router.get("/pages/{page_id}", response_model=MonitoredPageOut)
async def get_monitored_page(
    page_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    page = _get_user_page(db, page_id, current_user.id)
    stats = get_page_aggregate_stats(db, page.id)
    return _page_to_out(page, stats)


@router.put("/pages/{page_id}", response_model=MonitoredPageOut)
async def update_monitored_page(
    page_id: int,
    payload: MonitoredPageUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    page = _get_user_page(db, page_id, current_user.id)

    if payload.name is not None:
        page.name = payload.name
    if payload.monitor_interval_minutes is not None:
        page.monitor_interval_minutes = _normalize_monitor_interval(payload.monitor_interval_minutes)
    if payload.max_posts_per_scan is not None:
        page.max_posts_per_scan = max(_target_posts(), min(120, payload.max_posts_per_scan))
    if payload.retention_days is not None:
        page.retention_days = max(7, min(90, payload.retention_days))
    if payload.auto_repair_enabled is not None:
        page.description = _set_auto_repair_enabled_in_description(
            page.description,
            bool(payload.auto_repair_enabled),
        )
    if payload.is_active is not None:
        page.is_active = payload.is_active

    db.commit()
    db.refresh(page)
    stats = get_page_aggregate_stats(db, page.id)
    return _page_to_out(page, stats)


@router.delete("/pages/{page_id}")
async def delete_monitored_page(
    page_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    page = _get_user_page(db, page_id, current_user.id)
    page_name = page.name

    lock_owner = f"delete_page:{page_id}"
    lock_acquired = acquire_background_write_lock(blocking=True, timeout=12, owner=lock_owner)
    if not lock_acquired:
        raise HTTPException(
            status_code=409,
            detail="Hệ thống đang bận ghi dữ liệu monitor. Vui lòng thử xóa lại sau vài giây.",
        )

    try:
        # Đánh dấu inactive sớm để scheduler không tiếp tục quét trong lúc xóa.
        page.is_active = False
        db.flush()
        db.delete(page)

        retries = 5
        for attempt in range(retries):
            try:
                db.commit()
                return {"detail": f"Đã xóa trang '{page_name}' và toàn bộ dữ liệu liên quan."}
            except OperationalError as exc:
                db.rollback()
                if "database is locked" not in str(exc).lower() or attempt >= retries - 1:
                    raise
                time.sleep(min(1.6, 0.25 * (attempt + 1)))
                # Re-load and retry delete because rollback cancels pending ORM delete.
                page_retry = _get_user_page(db, page_id, current_user.id)
                page_retry.is_active = False
                db.flush()
                db.delete(page_retry)
    finally:
        release_background_write_lock()


# ---------------------------------------------------------------------------
# Manual refresh
# ---------------------------------------------------------------------------

@router.post("/pages/{page_id}/refresh")
async def refresh_page(
    page_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Bắt đầu quét nền — trả về ngay; UI làm mới / poll để thấy bài mới."""
    page = _get_user_page(db, page_id, current_user.id)
    _spawn_scan_thread(_background_refresh_scan, page_id, current_user.id)
    stats = get_page_aggregate_stats(db, page.id)
    return {
        "status": "started",
        "detail": f"Đang quét «{page.name}» nền — làm mới trang sau vài chục giây.",
        "page_id": page_id,
        "page": _page_to_out(page, stats).model_dump(),
    }


@router.post("/pages/{page_id}/repair")
async def repair_page_data(
    page_id: int,
    max_posts: int = Query(30, ge=5, le=120),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Sửa nhanh dữ liệu bài rỗng/thiếu bình luận cho trang đã theo dõi."""
    page = _get_user_page(db, page_id, current_user.id)
    _spawn_scan_thread(_background_repair_scan, page_id, current_user.id, int(max_posts))
    stats = get_page_aggregate_stats(db, page.id)
    return {
        "status": "started",
        "detail": f"Đang sửa dữ liệu bài viết của «{page.name}» ở chế độ nền.",
        "page_id": page_id,
        "page": _page_to_out(page, stats).model_dump(),
    }


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------

@router.get("/pages/{page_id}/posts", response_model=list[MonitoredPostOut])
async def list_page_posts(
    page_id: int,
    sort: str = Query("newest", pattern="^(newest|oldest|risk)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _get_user_page(db, page_id, current_user.id)

    q = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id)
    if sort == "newest":
        q = q.order_by(MonitoredPost.created_at.desc())
    elif sort == "oldest":
        q = q.order_by(MonitoredPost.created_at.asc())
    elif sort == "risk":
        q = q.order_by(MonitoredPost.risk_score.desc())

    posts = q.offset(offset).limit(limit).all()
    out: list[MonitoredPostOut] = []
    for p in posts:
        row = MonitoredPostOut.model_validate(p)
        row = row.model_copy(update={"data_quality_status": _post_data_quality_status(p)})
        out.append(row)
    return out


@router.get("/pages/{page_id}/posts/{post_id}", response_model=PostDetailOut)
async def get_post_detail(
    page_id: int,
    post_id: int,
    backfill: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _get_user_page(db, page_id, current_user.id)

    post = db.query(MonitoredPost).filter(
        MonitoredPost.id == post_id,
        MonitoredPost.page_id == page_id,
    ).first()
    if not post:
        raise HTTPException(status_code=404, detail="Bài viết không tồn tại.")

    comments = db.query(PageComment).filter(
        PageComment.post_id == post.id,
    ).order_by(PageComment.created_at.desc()).all()
    min_target = (
        _youtube_monitor_comment_target()
        if (post.platform or "").lower() == "youtube"
        else _target_comments()
    )
    sync_notice = None
    sync_status = None
    if backfill and len(comments) < min_target:
        cooldown_minutes = max(1, int(getattr(settings, "PAGE_MONITOR_POST_BACKFILL_COOLDOWN_MINUTES", 5) or 5))
        last_scan = getattr(post, "last_comment_scan_at", None)
        recent_scan = bool(last_scan and last_scan >= (datetime.utcnow() - timedelta(minutes=cooldown_minutes)))
        if recent_scan:
            sync_notice = f"Hệ thống vừa đồng bộ bình luận gần đây ({cooldown_minutes} phút). Vui lòng thử lại sau."
            sync_status = "cooldown"
        else:
            lock_acquired = acquire_background_write_lock(
                blocking=True,
                timeout=6,
                owner=f"post_detail_backfill:{post.id}",
            )
            if not lock_acquired:
                sync_notice = "Hệ thống đang bận đồng bộ dữ liệu. Sẽ tự cập nhật lại sau."
                sync_status = "busy"
            else:
                try:
                    added = backfill_comments_for_monitored_post(db, post)
                    if added:
                        db.commit()
                        db.refresh(post)
                        comments = db.query(PageComment).filter(
                            PageComment.post_id == post.id,
                        ).order_by(PageComment.created_at.desc()).all()
                        sync_status = "updated"
                    else:
                        sync_status = "no_change"
                except OperationalError as oe:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    if "database is locked" in str(oe).lower():
                        sync_notice = "Hệ thống đang bận ghi dữ liệu. Vui lòng tải lại sau ít giây."
                        sync_status = "busy"
                        logger.info("post_detail backfill locked post_id=%s", post.id)
                    else:
                        logger.warning("post_detail backfill operational error post_id=%s: %s", post.id, oe)
                except Exception as e:
                    logger.warning("post_detail backfill comments failed post_id=%s: %s", post.id, e)
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    sync_notice = "Không thể đồng bộ bình luận lúc này."
                    sync_status = "error"
                finally:
                    release_background_write_lock()

    analysis_comments = [
        c for c in comments if not _is_link_heavy_comment_text((c.comment_text or "").strip())
    ]

    is_youtube_post = (post.platform or "").lower() == "youtube"
    total = int(post.total_comments or 0) if is_youtube_post else len(analysis_comments)
    pos = int(post.positive_count or 0) if is_youtube_post else sum(1 for c in analysis_comments if c.sentiment == "positive")
    neg = int(post.negative_count or 0) if is_youtube_post else sum(1 for c in analysis_comments if c.sentiment == "negative")
    neu = int(post.neutral_count or 0) if is_youtube_post else max(0, total - pos - neg)

    def _engagement(c: PageComment) -> int:
        return (c.like_count or 0) + 2 * (c.reply_count or 0)

    by_eng = sorted(analysis_comments, key=_engagement, reverse=True)
    featured_src = [
        c
        for c in by_eng
        if _engagement(c) > 0 and not _is_link_heavy_comment_text(c.comment_text or "")
    ][:5]
    if not featured_src and by_eng:
        fallback_non_spam = [c for c in by_eng if not _is_link_heavy_comment_text(c.comment_text or "")]
        featured_src = (fallback_non_spam or by_eng)[: min(3, len(by_eng))]

    post_out = MonitoredPostOut.model_validate(post).model_copy(
        update={"data_quality_status": _post_data_quality_status(post)}
    )
    cleaned_content = sanitize_fb_display_text(post_out.content_text, author_name=post_out.author_name)
    if cleaned_content is not None:
        post_out = post_out.model_copy(update={"content_text": cleaned_content})

    def _clean_comment(t: str) -> str:
        return sanitize_fb_display_text(t) or t

    comments_out = []
    for c in analysis_comments:
        ct = _clean_comment(c.comment_text)
        comments_out.append(
            PageCommentOut.model_validate(c).model_copy(
                update={"comment_text": ct, "is_display_sample": is_youtube_post}
            )
        )
    featured_out = [
        PageCommentOut.model_validate(c).model_copy(
            update={"comment_text": _clean_comment(c.comment_text)}
        )
        for c in featured_src
    ]

    cap = (
        _youtube_monitor_comment_target()
        if (post.platform or "").lower() == "youtube"
        else _target_comments()
    )

    yt_ctx: dict[str, Any] | None = None
    coverage_info: dict[str, Any] | None = None
    aggregate_sentiment: dict[str, Any] | None = None
    if is_youtube_post:
        max_fetch = max(100, min(10000, int(getattr(settings, "YOUTUBE_MAX_COMMENTS_PER_VIDEO", 5000) or 5000)))
        tgt = _youtube_monitor_comment_target()
        ord_key = _youtube_comment_order()
        ord_labels = {"relevance": "Liên quan nhất", "time": "Mới nhất"}
        api_total: int | None = None
        vid = (post.fb_post_id or "").strip()
        if vid and is_youtube_configured():
            vd = get_video_details(vid)
            if vd:
                api_total = int(vd.get("comment_count") or 0)
        stored_n = len(analysis_comments)
        analyzed_n = total
        capped = bool(
            api_total is not None
            and api_total > analyzed_n
            and analyzed_n >= min(tgt, max_fetch)
        )
        texts_insight = [(c.comment_text or "").strip() for c in analysis_comments if (c.comment_text or "").strip()]
        yt_ctx = {
            "api_comment_count": api_total,
            "stored_comment_count": stored_n,
            "analyzed_comment_count": analyzed_n,
            "target_per_scan": tgt,
            "comment_order": ord_key,
            "comment_order_label": ord_labels.get(ord_key, ord_key),
            "max_fetch_config": max_fetch,
            "fetch_capped_by_config": capped,
            "replies_enabled": bool(getattr(settings, "YOUTUBE_FETCH_REPLIES", False)),
            "owner_insight": build_youtube_owner_insight(
                texts_insight,
                positive=pos,
                negative=neg,
                neutral=neu,
            ),
            "quota_note": (
                "commentThreads.list ~1 đơn vị quota/trang (~100 BL); comments.list (replies) ~1 đơn vị mỗi lần gọi."
            ),
        }
        coverage_pct = (
            round(min(100.0, (total / max(1, api_total)) * 100), 1)
            if api_total is not None and api_total > 0
            else (100.0 if total > 0 else 0.0)
        )
        dominant = "neutral"
        if neg >= max(pos, neu):
            dominant = "negative"
        elif pos >= max(neg, neu):
            dominant = "positive"
        confidence = min(
            0.99,
            round(0.35 + min(0.45, total / 2500) + min(0.2, coverage_pct / 100 * 0.2), 3),
        )
        aggregate_sentiment = {
            "total_comments_analyzed": total,
            "positive_count": pos,
            "neutral_count": neu,
            "negative_count": neg,
            "positive_ratio": round(pos / max(1, total) * 100, 1),
            "neutral_ratio": round(neu / max(1, total) * 100, 1),
            "negative_ratio": round(neg / max(1, total) * 100, 1),
            "analysis_coverage": coverage_pct,
            "dominant_sentiment": dominant,
            "confidence_score": confidence,
        }
        coverage_info = {
            "fetched_count": total,
            "estimated_total": api_total,
            "is_full_scan": bool(api_total is None or total >= api_total),
            "status": "partial_quota_limited" if capped else "completed",
        }

    trend_insight = assess_post_trend_with_content(
        cleaned_content if cleaned_content is not None else post_out.content_text,
        pos,
        neg,
        neu,
        post_sentiment=post_out.sentiment,
    )

    return PostDetailOut(
        post=post_out,
        comments=comments_out,
        display_comments=comments_out,
        featured_comments=featured_out,
        sentiment_summary={
            "total": total,
            "positive": pos,
            "negative": neg,
            "neutral": neu,
            "positive_ratio": round(pos / max(1, total) * 100, 1),
            "negative_ratio": round(neg / max(1, total) * 100, 1),
        },
        action_recommendation=build_post_action_recommendation(pos, neg, neu),
        trend_insight=trend_insight,
        monitor_comment_cap=cap,
        youtube_comment_context=yt_ctx,
        aggregate_sentiment=aggregate_sentiment,
        coverage_info=coverage_info,
        sync_notice=sync_notice,
        sync_status=sync_status,
    )


@router.post("/pages/{page_id}/posts/{post_id}/reply-draft")
async def draft_post_reply(
    page_id: int,
    post_id: int,
    payload: ReplyDraftRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Soạn bản nháp phản hồi cho bài/comment tiêu cực. Không tự đăng."""
    _get_user_page(db, page_id, current_user.id)
    post = db.query(MonitoredPost).filter(
        MonitoredPost.id == post_id,
        MonitoredPost.page_id == page_id,
    ).first()
    if not post:
        raise HTTPException(status_code=404, detail="Bài viết không tồn tại.")
    context = (payload.text or post.content_text or post.post_url or "").strip()
    rule = draft_reply(context, tone=payload.tone, risk_level=post.risk_level or "LOW")
    llm_text = generate_reply_draft(context, payload.tone)
    if llm_text:
        rule["draft"] = llm_text
        rule["source"] = "llm"
    else:
        rule["source"] = "rule_based"
    return rule


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

@router.get("/pages/{page_id}/ai-insights")
async def get_monitor_ai_insights(
    page_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Gói AI sau crawl — không chặn crawler; có thể trả insufficient_data khi thiếu Gemini/nội dung.
    """
    page = _get_user_page(db, page_id, current_user.id)
    if getattr(page, "is_demo_data", False):
        st = get_page_aggregate_stats(db, page.id)
        neg_r = st.get("negative_comments", 0) / max(1, st.get("total_comments", 1))
        return {
            "page_id": page_id,
            "page_name": page.name,
            "is_demo_data": True,
            "insufficient_data": False,
            "demo_notice": "Đây là gói insight minh họa từ dữ liệu demo — không thay thế phân tích thời gian thực.",
            "trust_brief": {
                "lines": [
                    f"Tổng {st.get('total_posts', 0)} bài và khoảng {st.get('total_comments', 0)} bình luận mẫu trong DB.",
                    f"Phân bổ cảm xúc BL gần đúng: +{st.get('positive_comments', 0)} / ~{st.get('neutral_comments', 0)} / −{st.get('negative_comments', 0)}.",
                    f"Mức rủi ro gợi ý: {st.get('risk_level', 'LOW')} (tỷ lệ tiêu cực ~{round(neg_r * 100)}%).",
                    "Khi tắt REPUTA_SOCIAL_DEMO_MODE, crawler/API sẽ thay thế toàn bộ bằng dữ liệu thật.",
                    "Trình bày này giúp sếp non-tech thấy luồng sản phẩm đầy đủ trong buổi demo.",
                ],
                "sentiment_overview": "Dữ liệu minh họa có hỗn hợp tích cực / trung lập / tiêu cực để kiểm thử biểu đồ và cảnh báo.",
                "risk_hint": "Ưu tiên xem các bài có nhiều phản hồi tiêu cực và tương tác cao (demo đã phân bổ sẵn).",
            },
            "risk_panel": {
                "score": int(st.get("risk_score") or 0),
                "reasons": [
                    "Chỉ mang tính minh họa — không phản ánh sự kiện thật trên mạng xã hội.",
                    f"Thống kê đồng bộ với DB: {st.get('total_comments', 0)} bình luận đã lưu.",
                ],
                "trigger_words": ["ship", "đổi trả", "phản hồi", "chậm", "hỗ trợ"],
            },
            "comment_intel": "Mẫu BL gồm câu hỏi vận hành, khiếu nại giao hàng, khen ngợi và spam nhẹ — đủ để thử lọc & sentiment.",
            "suggested_actions": [
                "Chuẩn bị macro trả lời cho 3–5 tình huống xuất hiện thường xuyên trong demo.",
                "Theo dõi biểu đồ trên trang chi tiết nguồn sau khi bật crawl thật.",
                "Thống nhất owner nội dung trước khi phản hồi công khai các BL tiêu cực.",
            ],
        }
    recent = (
        db.query(MonitoredPost)
        .filter(MonitoredPost.page_id == page_id)
        .order_by(MonitoredPost.created_at.desc())
        .limit(12)
        .all()
    )
    posts_payload = [
        {
            "id": p.id,
            "content_text": (p.content_text or "")[:4500],
            "post_url": p.post_url,
            "sentiment": p.sentiment or "neutral",
            "risk_score": p.risk_score,
            "total_comments": p.total_comments or 0,
        }
        for p in recent
    ]
    stats = get_page_aggregate_stats(db, page.id)
    stats_line = (
        f"bài_trong_DB={stats.get('total_posts', 0)}, "
        f"cmt:+={stats.get('positive_comments', 0)},-={stats.get('negative_comments', 0)}, "
        f"risk_level={stats.get('risk_level', '')}"
    )
    pack = generate_page_monitor_insights_pack(
        page_name=page.name or "",
        page_url=page.url or "",
        page_type=page.page_type or "",
        posts=posts_payload,
        stats_line=stats_line,
    )
    if isinstance(pack, dict):
        pack.setdefault("page_id", page_id)
        pack.setdefault("page_name", page.name)
    return pack


@router.get("/pages/{page_id}/stats", response_model=PageStatsOut)
async def get_page_stats(
    page_id: int,
    days: int = Query(30, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    page = _get_user_page(db, page_id, current_user.id)
    stats = get_page_aggregate_stats(db, page.id)
    # SQLite + pooling: tránh cursor/session stale sau các aggregate đọc lớn.
    db.expire_all()

    cutoff = datetime.utcnow() - timedelta(days=days)
    recent_posts = db.query(MonitoredPost).filter(
        MonitoredPost.page_id == page_id,
        MonitoredPost.created_at >= cutoff,
    ).all()

    # Build day-by-day data — cùng nguồn với KPI (bình luận), không dùng sentiment của bài
    from collections import defaultdict
    sentiment_by_day: dict[str, dict] = defaultdict(lambda: {"positive": 0, "negative": 0, "neutral": 0})
    posts_by_day: dict[str, int] = defaultdict(int)

    for p in recent_posts:
        day_key = (p.created_at or p.posted_at or datetime.utcnow()).strftime("%Y-%m-%d")
        posts_by_day[day_key] += 1

    post_ids = [p.id for p in recent_posts]
    if post_ids:
        comment_rows = db.query(PageComment).filter(PageComment.post_id.in_(post_ids)).all()
        post_by_id = {p.id: p for p in recent_posts}
        for c in comment_rows:
            parent = post_by_id.get(c.post_id)
            if not parent:
                continue
            day_key = (parent.created_at or parent.posted_at or datetime.utcnow()).strftime("%Y-%m-%d")
            lab = c.sentiment or "neutral"
            if lab in sentiment_by_day[day_key]:
                sentiment_by_day[day_key][lab] += 1

    sorted_days = sorted(sentiment_by_day.keys())
    sentiment_timeline = [
        {"date": d, **sentiment_by_day[d]} for d in sorted_days
    ]
    posts_timeline = [
        {"date": d, "count": posts_by_day[d]} for d in sorted(posts_by_day.keys())
    ]

    return PageStatsOut(
        page_id=page_id,
        sentiment_by_day=sentiment_timeline,
        posts_by_day=posts_timeline,
        **stats,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_user_page(db: Session, page_id: int, user_id: int) -> MonitoredPage:
    page = db.query(MonitoredPage).filter(
        MonitoredPage.id == page_id,
        MonitoredPage.user_id == user_id,
    ).first()
    if not page:
        raise HTTPException(status_code=404, detail="Trang không tồn tại hoặc không thuộc về bạn.")
    return page


def _page_to_out(page: MonitoredPage, stats: dict) -> MonitoredPageOut:
    return MonitoredPageOut(
        id=page.id,
        user_id=page.user_id,
        name=page.name,
        url=page.url,
        normalized_url=page.normalized_url,
        page_type=page.page_type,
        avatar_url=page.avatar_url,
        description=page.description,
        monitor_interval_minutes=page.monitor_interval_minutes,
        max_posts_per_scan=page.max_posts_per_scan,
        retention_days=page.retention_days,
        auto_repair_enabled=_parse_auto_repair_enabled(page.description),
        last_scanned_at=page.last_scanned_at,
        last_success_at=getattr(page, "last_success_at", None),
        scan_status=getattr(page, "scan_status", None),
        scan_message=getattr(page, "scan_message", None),
        scan_found_count=getattr(page, "scan_found_count", 0) or 0,
        scan_started_at=getattr(page, "scan_started_at", None),
        scan_finished_at=getattr(page, "scan_finished_at", None),
        crawl_duration_seconds=getattr(page, "crawl_duration_seconds", None),
        latest_posts_count=getattr(page, "latest_posts_count", None) or 0,
        last_error_code=getattr(page, "last_error_code", None),
        health_status=getattr(page, "health_status", None),
        total_posts=stats.get("total_posts", page.total_posts or 0),
        is_active=page.is_active,
        created_at=page.created_at,
        updated_at=page.updated_at,
        positive_count=stats.get("positive_comments", 0),
        negative_count=stats.get("negative_comments", 0),
        neutral_count=stats.get("neutral_comments", 0),
        risk_score=stats.get("risk_score", 0.0),
        risk_level=stats.get("risk_level", "LOW"),
        is_demo_data=bool(getattr(page, "is_demo_data", False)),
        comments_count_24h=int(stats.get("comments_count_24h") or 0),
        negative_comments_24h=int(stats.get("negative_comments_24h") or 0),
        negative_ratio_24h=stats.get("negative_ratio_24h"),
    )
