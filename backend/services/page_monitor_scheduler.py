"""
Page Monitor Scheduler — runs periodically to scan monitored pages for new posts,
crawl comments, analyze sentiment, and clean up old data.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler

from backend.config import settings
from backend.database import SessionLocal
from backend.models import MonitoredPage
from backend.services.page_monitor_runtime import is_auto_crawl_paused
from backend.services.page_monitor_service import (
    scan_page_for_new_posts,
    cleanup_old_data,
    check_and_alert,
    repair_monitored_posts_for_page,
)
from backend.services.db_write_lock import (
    acquire_background_write_lock,
    release_background_write_lock,
    recover_stale_background_write_lock,
)

logger = logging.getLogger("page_monitor_scheduler")
AUTO_REPAIR_MARKER = "[AUTO_REPAIR:"
_THROTTLE_LOCK = threading.Lock()
_THROTTLED_LAST: dict[str, float] = {}
_SUMMARY_LOCK = threading.Lock()
_SUMMARY_LAST_TS = 0.0
_SUMMARY_INTERVAL_S = 600.0
_SUMMARY = {"cycles": 0, "skipped": 0, "new_posts": 0}


def _log_throttled(level: int, key: str, every_seconds: float, message: str, *args) -> bool:
    now = time.monotonic()
    with _THROTTLE_LOCK:
        last = _THROTTLED_LAST.get(key, 0.0)
        if now - last < every_seconds:
            return False
        _THROTTLED_LAST[key] = now
    logger.log(level, message, *args)
    return True


def _summary_tick(skipped: bool = False, new_posts: int = 0) -> None:
    global _SUMMARY_LAST_TS
    now = time.monotonic()
    with _SUMMARY_LOCK:
        _SUMMARY["cycles"] = int(_SUMMARY.get("cycles", 0)) + 1
        if skipped:
            _SUMMARY["skipped"] = int(_SUMMARY.get("skipped", 0)) + 1
        if new_posts:
            _SUMMARY["new_posts"] = int(_SUMMARY.get("new_posts", 0)) + int(new_posts)
        if now - _SUMMARY_LAST_TS < _SUMMARY_INTERVAL_S:
            return
        _SUMMARY_LAST_TS = now
        snapshot = dict(_SUMMARY)
    logger.info(
        "[PAGE-MONITOR] 10m summary cycles=%s skipped=%s new_posts=%s",
        snapshot.get("cycles", 0),
        snapshot.get("skipped", 0),
        snapshot.get("new_posts", 0),
    )

_scheduler: BackgroundScheduler | None = None
_cycle_lock = threading.Lock()
_status_lock = threading.Lock()
_last_cycle_status: dict[str, Any] = {
    "running": False,
    "last_started_at": None,
    "last_finished_at": None,
    "last_elapsed_seconds": 0.0,
    "last_outcome": "idle",
    "last_skip_reason": None,
    "last_error": "",
    "lock_wait_seconds": 0.0,
    "lock_acquired": False,
    "pages_total": 0,
    "pages_scanned": 0,
    "pages_succeeded": 0,
    "pages_failed": 0,
    "new_posts_found": 0,
}


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _update_cycle_status(**kwargs: Any) -> None:
    with _status_lock:
        _last_cycle_status.update(kwargs)


def get_page_monitor_cycle_status() -> dict[str, Any]:
    with _status_lock:
        return dict(_last_cycle_status)


def _cycle_max_run_seconds() -> int:
    """
    Giới hạn runtime mỗi cycle để tránh chồng scheduler khi user chọn 1-2 phút.
    - tick=1 => ~55s
    - tick=2 => ~115s
    - cap tối đa 300s cho chu kỳ dài.
    """
    tick = max(1, int(getattr(settings, "PAGE_MONITOR_TICK_MINUTES", 2) or 2))
    return max(45, min(300, tick * 60 - 5))


def _stale_cycle_seconds() -> int:
    return max(120, int(getattr(settings, "PAGE_MONITOR_STALE_CYCLE_SECONDS", 420) or 420))


def _source_scan_budget_seconds(cycle_max_seconds: int) -> int:
    """Per-source time budget. IG/TikTok Crawl4AI often needs >120s (scroll + JS)."""
    configured = max(30, int(getattr(settings, "PAGE_MONITOR_SCAN_BUDGET_SECONDS", 180) or 180))
    cap = min(300, max(90, cycle_max_seconds - 10))
    return max(35, min(configured, cap))


def _mark_stale_crawls_failed() -> int:
    stale_after = max(120, int(getattr(settings, "PAGE_MONITOR_STALE_SOURCE_SECONDS", 360) or 360))
    cutoff = datetime.utcnow() - timedelta(seconds=stale_after)
    db = SessionLocal()
    try:
        rows = db.query(MonitoredPage).filter(
            MonitoredPage.scan_status.in_(["pending", "scanning", "discovering", "processing", "crawling"]),
            MonitoredPage.scan_started_at != None,
            MonitoredPage.scan_started_at < cutoff,
        ).all()
        for page in rows:
            page.scan_status = "timeout"
            page.health_status = "degraded"
            page.last_error_code = "crawl_timeout"
            page.scan_message = (
                "Crawl trước đó đã quá thời gian và được hệ thống tự khôi phục. "
                "Bạn có thể bấm Crawl lại ngay; nếu lặp lại, nền tảng có thể đang chặn hoặc phản hồi quá chậm."
            )
            page.scan_finished_at = datetime.utcnow()
            if page.scan_started_at:
                page.crawl_duration_seconds = max(0.0, (page.scan_finished_at - page.scan_started_at).total_seconds())
        if rows:
            db.commit()
        return len(rows)
    except Exception:
        db.rollback()
        return 0
    finally:
        db.close()


def _recover_stale_cycle_if_needed() -> bool:
    if not _cycle_lock.locked():
        return False
    status = get_page_monitor_cycle_status()
    started_raw = status.get("last_started_at")
    if not started_raw:
        return False
    try:
        started = datetime.fromisoformat(str(started_raw).replace("Z", ""))
    except Exception:
        return False
    age = (datetime.utcnow() - started).total_seconds()
    if age < _stale_cycle_seconds():
        return False
    recovered_writer = recover_stale_background_write_lock(_stale_cycle_seconds())
    try:
        _cycle_lock.release()
    except RuntimeError:
        pass
    stale_pages = _mark_stale_crawls_failed()
    _update_cycle_status(
        running=False,
        last_finished_at=_utc_now_iso(),
        last_elapsed_seconds=round(age, 2),
        last_outcome="timeout_recovered",
        last_skip_reason="stale_cycle_recovered",
        last_error=f"Recovered stale cycle after {age:.0f}s; writer_recovered={recovered_writer}; stale_sources={stale_pages}",
        lock_acquired=False,
    )
    logger.warning("[PAGE-MONITOR] Đã recovery cycle bị kẹt %.0fs; stale_sources=%s", age, stale_pages)
    return True


def _page_auto_repair_enabled(page: MonitoredPage) -> bool:
    desc = (getattr(page, "description", None) or "").strip()
    if AUTO_REPAIR_MARKER not in desc:
        return bool(getattr(settings, "PAGE_MONITOR_AUTO_REPAIR_ENABLED", True))
    try:
        raw = desc.split(AUTO_REPAIR_MARKER, 1)[1].split("]", 1)[0].strip().lower()
    except Exception:
        return bool(getattr(settings, "PAGE_MONITOR_AUTO_REPAIR_ENABLED", True))
    return raw in {"1", "true", "yes", "on"}


def _run_single_monitor_scan_worker(
    page_id: int,
    scan_budget: float,
    cycle_started: float,
    cycle_max_seconds: float,
) -> dict[str, Any]:
    """Một nguồn = session DB riêng + một slot semaphore — cho phép crawl song song."""
    out: dict[str, Any] = {
        "page_id": page_id,
        "ok": False,
        "new_posts": 0,
        "error": None,
        "scan_status": None,
    }
    slot_timeout = max(45.0, min(180.0, float(scan_budget) + 45.0))
    if not acquire_background_write_lock(
        blocking=True,
        timeout=slot_timeout,
        owner=f"page_monitor_worker:{page_id}",
    ):
        out["error"] = "writer_busy"
        logger.warning("[PAGE-MONITOR] Không có slot crawl (đợi %.0fs) page_id=%s", slot_timeout, page_id)
        return out

    db = SessionLocal()
    try:
        page = db.query(MonitoredPage).filter(
            MonitoredPage.id == page_id,
            MonitoredPage.is_active == True,
        ).first()
        if not page:
            out["error"] = "inactive_or_deleted"
            return out

        source_started = time.monotonic()
        remaining_cycle = max(15, int(cycle_max_seconds - (time.monotonic() - cycle_started) - 5))
        deadline = time.monotonic() + min(scan_budget, remaining_cycle)

        new_posts = scan_page_for_new_posts(db, page, scan_deadline=deadline)
        out["new_posts"] = len(new_posts or [])
        out["ok"] = True
        db.refresh(page)
        out["scan_status"] = getattr(page, "scan_status", None)

        for post in new_posts or []:
            if post.id:
                check_and_alert(page.id, post.id)

        try:
            from backend.services.topic_alert_engine import run_topic_evaluation_for_user_id

            n_topic_alerts, _ = run_topic_evaluation_for_user_id(db, page.user_id)
            if n_topic_alerts > 0:
                logger.info(
                    "[PAGE-MONITOR] Sau quét: tạo %s cảnh báo chủ đề (page_id=%s)",
                    n_topic_alerts,
                    page_id,
                )
        except Exception as ev:
            logger.debug("[PAGE-MONITOR] evaluate topic alerts page_id=%s: %s", page_id, ev)

        if time.monotonic() - cycle_started < cycle_max_seconds * 0.8:
            cleanup_old_data(db, page)

        db.refresh(page)
        if (
            _page_auto_repair_enabled(page)
            and page.page_type not in {"instagram", "tiktok", "youtube", "reddit"}
            and time.monotonic() - cycle_started < cycle_max_seconds * 0.9
        ):
            try:
                repair_result = repair_monitored_posts_for_page(
                    db=db,
                    page=page,
                    max_posts=max(10, int(getattr(settings, "PAGE_MONITOR_AUTO_REPAIR_MAX_POSTS", 20))),
                    min_comments=max(10, int(getattr(settings, "PAGE_MONITOR_MIN_COMMENTS", 50))),
                )
                if repair_result.get("repaired_posts", 0) > 0:
                    logger.info(
                        "[PAGE-MONITOR] Auto-repair page_id=%s repaired=%s",
                        page.id,
                        repair_result.get("repaired_posts", 0),
                    )
            except Exception as re:
                logger.warning("[PAGE-MONITOR] Auto-repair lỗi page_id=%s: %s", page.id, re)

        logger.debug(
            "[PAGE-MONITOR] Xong source id=%s elapsed=%.1fs new_posts=%s status=%s",
            page_id,
            time.monotonic() - source_started,
            out["new_posts"],
            out.get("scan_status"),
        )
    except Exception as e:
        logger.error("[PAGE-MONITOR] Lỗi khi quét page_id=%s: %s", page_id, e)
        out["error"] = str(e)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()
        release_background_write_lock()

    return out


def _safe_shutdown_scheduler_instance(s: BackgroundScheduler | None) -> None:
    if s is None:
        return
    try:
        s.pause()
    except Exception:
        pass
    try:
        s.remove_all_jobs()
    except Exception:
        pass
    try:
        s.shutdown(wait=False)
    except Exception:
        pass


def _run_page_monitor_cycle():
    """Main scheduler job: scan active pages — **song song** tối đa N nguồn (ThreadPoolExecutor)."""
    _recover_stale_cycle_if_needed()
    recovered_sources = _mark_stale_crawls_failed()
    if recovered_sources:
        logger.warning("[PAGE-MONITOR] Đã đánh dấu timeout %s source crawl cũ trước khi chạy cycle mới.", recovered_sources)
    if not _cycle_lock.acquire(blocking=False):
        _summary_tick(skipped=True, new_posts=0)
        _log_throttled(logging.DEBUG, "pm_cycle_lock_busy", 300.0, "[PAGE-MONITOR] Chu kỳ trước vẫn đang chạy, bỏ qua lần gọi mới.")
        _update_cycle_status(
            running=False,
            last_finished_at=_utc_now_iso(),
            last_outcome="skipped",
            last_skip_reason="cycle_lock_busy",
            lock_acquired=False,
        )
        return

    parallel_cfg = max(1, min(12, int(getattr(settings, "PAGE_MONITOR_PARALLEL_SOURCE_SCANS", 3) or 3)))
    _update_cycle_status(
        running=True,
        last_started_at=_utc_now_iso(),
        last_finished_at=None,
        last_elapsed_seconds=0.0,
        last_outcome="running",
        last_skip_reason=None,
        last_error="",
        lock_wait_seconds=0.0,
        lock_acquired=False,
        pages_total=0,
        pages_scanned=0,
        pages_succeeded=0,
        pages_failed=0,
        new_posts_found=0,
    )
    try:
        logger.info(
            "[%s] [PAGE-MONITOR] Bắt đầu quét (song song tối đa %s nguồn/lần)...",
            datetime.now(),
            parallel_cfg,
        )
        started = time.monotonic()
        cycle_max_seconds = _cycle_max_run_seconds()

        if is_auto_crawl_paused():
            _summary_tick(skipped=True, new_posts=0)
            logger.debug("[PAGE-MONITOR] Đang tạm dừng (API /monitor/scheduler/pause). Bỏ qua chu kỳ.")
            elapsed = time.monotonic() - started
            _update_cycle_status(
                running=False,
                last_finished_at=_utc_now_iso(),
                last_elapsed_seconds=round(elapsed, 2),
                last_outcome="skipped",
                last_skip_reason="paused",
            )
            return

        pages_total = 0
        pages_scanned = 0
        pages_succeeded = 0
        pages_failed = 0
        new_posts_found = 0
        last_error = ""
        cycle_outcome = "success"
        cycle_skip_reason = None

        db = SessionLocal()
        try:
            pages = db.query(MonitoredPage).filter(MonitoredPage.is_active == True).all()
            pages = sorted(pages, key=lambda p: p.last_scanned_at or datetime.min)
            pages_total = len(pages)
            _update_cycle_status(pages_total=pages_total)

            if not pages:
                _summary_tick(skipped=True, new_posts=0)
                logger.debug("[PAGE-MONITOR] Không có trang nào đang theo dõi.")
                cycle_outcome = "success"
                cycle_skip_reason = "no_active_pages"
                return

            scan_budget = _source_scan_budget_seconds(cycle_max_seconds)
            now = datetime.utcnow()
            page_ids_due: list[int] = []

            for page in pages:
                page = db.query(MonitoredPage).filter(
                    MonitoredPage.id == page.id,
                    MonitoredPage.is_active == True,
                ).first()
                if not page:
                    continue
                if time.monotonic() - started > cycle_max_seconds:
                    logger.warning("[PAGE-MONITOR] Hết time budget khi duyệt danh sách.")
                    cycle_outcome = "partial"
                    cycle_skip_reason = "cycle_budget_exceeded"
                    break

                default_interval = max(
                    2,
                    min(30, int(getattr(settings, "PAGE_MONITOR_DEFAULT_INTERVAL_MINUTES", 3) or 3)),
                )
                interval = max(2, int(page.monitor_interval_minutes or default_interval))
                if page.last_scanned_at and now - page.last_scanned_at < timedelta(minutes=interval):
                    continue
                page_ids_due.append(page.id)

            if not page_ids_due:
                _summary_tick(skipped=True, new_posts=0)
                logger.debug("[PAGE-MONITOR] Không có nguồn đến hạn trong tick này.")
                cycle_outcome = "success"
                cycle_skip_reason = "no_pages_due_this_tick"
            else:
                parallel = max(1, min(parallel_cfg, len(page_ids_due), 12))
                logger.debug(
                    "[PAGE-MONITOR] Queue %s nguồn — workers=%s — budget/source≈%ss",
                    len(page_ids_due),
                    parallel,
                    scan_budget,
                )
                with ThreadPoolExecutor(max_workers=parallel) as pool:
                    futures = {
                        pool.submit(
                            _run_single_monitor_scan_worker,
                            pid,
                            scan_budget,
                            started,
                            cycle_max_seconds,
                        ): pid
                        for pid in page_ids_due
                    }
                    worker_cap = min(600.0, max(90.0, float(cycle_max_seconds) + 45.0))
                    for fut in as_completed(futures):
                        pid = futures[fut]
                        try:
                            r = fut.result(timeout=worker_cap)
                        except Exception as ex:
                            logger.error("[PAGE-MONITOR] Worker lỗi page_id=%s: %s", pid, ex)
                            pages_failed += 1
                            cycle_outcome = "partial"
                            last_error = str(ex)[:400]
                            continue
                        pages_scanned += 1
                        if r.get("ok"):
                            pages_succeeded += 1
                            new_posts_found += int(r.get("new_posts") or 0)
                        else:
                            pages_failed += 1
                            err = r.get("error") or ""
                            if err:
                                last_error = str(err)[:400]
                            cycle_outcome = "partial"

        except Exception as e:
            logger.error(f"[PAGE-MONITOR] Lỗi scheduler: {e}")
            cycle_outcome = "failed"
            last_error = str(e)
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()

        elapsed = time.monotonic() - started
        _update_cycle_status(
            running=False,
            last_finished_at=_utc_now_iso(),
            last_elapsed_seconds=round(elapsed, 2),
            last_outcome=cycle_outcome,
            last_skip_reason=cycle_skip_reason,
            last_error=last_error,
            pages_total=pages_total,
            pages_scanned=pages_scanned,
            pages_succeeded=pages_succeeded,
            pages_failed=pages_failed,
            new_posts_found=new_posts_found,
        )
        logger.info(f"[{datetime.now()}] [PAGE-MONITOR] Kết thúc quét ({elapsed:.1f}s).")
        _summary_tick(skipped=False, new_posts=new_posts_found)
    finally:
        _cycle_lock.release()


def start_page_monitor_scheduler():
    """Start the APScheduler for page monitoring."""
    global _scheduler
    if _scheduler is not None:
        try:
            if getattr(_scheduler, "running", False):
                logger.info("[PAGE-MONITOR] Scheduler đã chạy, bỏ qua khởi động lặp.")
                return
        except Exception:
            pass
        _safe_shutdown_scheduler_instance(_scheduler)

    _scheduler = BackgroundScheduler(daemon=True)
    tick = max(1, int(settings.PAGE_MONITOR_TICK_MINUTES or 2))
    first_run = datetime.now() + timedelta(seconds=20)

    logger.info(f"[PAGE-MONITOR] Scheduler khởi động, chu kỳ {tick} phút, lần đầu lúc {first_run}")

    # One cycle can exceed the interval (crawl/Crawl4AI/sleeps); APScheduler would otherwise
    # log "Run time ... was missed" when the next fire is late. Grace ≈ 1.5× interval (min 5 min).
    _interval_sec = tick * 60
    misfire_grace = max(300, int(_interval_sec * 1.5))

    _scheduler.add_job(
        _run_page_monitor_cycle,
        'interval',
        minutes=tick,
        next_run_time=first_run,
        id="page_monitor_job",
        replace_existing=True,
        # Keep 2 instances to avoid APScheduler warning spam on long cycles.
        # Internal _cycle_lock still guarantees only one real cycle runs at once.
        max_instances=2,
        coalesce=True,
        misfire_grace_time=misfire_grace,
    )
    _scheduler.start()


def trigger_page_monitor_cycle_async() -> bool:
    """
    Trigger one cycle immediately in background.
    Return False when a cycle is already running.
    """
    if _cycle_lock.locked():
        _update_cycle_status(
            running=True,
            last_outcome="skipped",
            last_skip_reason="cycle_already_running",
        )
        return False
    t = threading.Thread(target=_run_page_monitor_cycle, daemon=True, name="page-monitor-cycle-now")
    t.start()
    return True


def shutdown_page_monitor_scheduler():
    """Gracefully shut down the page monitor scheduler."""
    global _scheduler
    if _scheduler is not None:
        _safe_shutdown_scheduler_instance(_scheduler)
        _scheduler = None


def page_monitor_scheduler_running() -> bool:
    """True khi APScheduler page monitor đã start và đang running."""
    return bool(_scheduler is not None and getattr(_scheduler, "running", False))


def page_monitor_scheduler_jobs() -> list[dict[str, str]]:
    if _scheduler is None:
        return []
    out: list[dict[str, str]] = []
    for job in _scheduler.get_jobs():
        out.append(
            {
                "id": str(job.id),
                "trigger": str(job.trigger),
                "next_run_time": str(job.next_run_time),
            }
        )
    return out
