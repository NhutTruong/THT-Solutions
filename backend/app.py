"""
Reputa Demo - Main Application
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio
import logging

from backend.config import settings
from backend.logging_config import configure_logging
from backend.database import init_db
from backend.api import auth, analyze, crawl, topics, news, statistics, alerts, dashboard, reports, url_analyzer, digest, page_monitor, rag_chat
from backend.services.alert_scheduler import run_alert_scheduler
from backend.services.scheduler_service import (
    start_scheduler,
    shutdown_scheduler,
    auto_pilot_scheduler_running,
    get_auto_pilot_cycle_status,
    auto_pilot_scheduler_jobs,
)
from backend.services.page_monitor_scheduler import (
    start_page_monitor_scheduler,
    shutdown_page_monitor_scheduler,
    page_monitor_scheduler_running,
    get_page_monitor_cycle_status,
    page_monitor_scheduler_jobs,
)
from backend.services.topic_alert_engine import internal_alert_health_snapshot
# Setup logging (single central place)
configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    # Startup
    logger.info("Starting Reputa Demo...")
    scheduler_task = None
    # Lỗi DB là lỗi khởi động nghiêm trọng; dừng app để deploy không chạy trong trạng thái hỏng ngầm.
    init_db()
    logger.info("Database initialized")
    try:
        if not getattr(settings, "REPUTA_BACKGROUND_JOBS", True):
            logger.info(
                "Background jobs tắt (REPUTA_BACKGROUND_JOBS=false) — không chạy alert / auto-pilot / page monitor."
            )
        else:
            if settings.ALERT_SCHEDULE_ENABLED:
                scheduler_task = asyncio.create_task(run_alert_scheduler())
                logger.info("Alert scheduler started")

            if settings.AUTO_PILOT_ENABLED:
                start_scheduler()
                logger.info("Auto-pilot scheduler started")
            else:
                logger.info("Auto-pilot scheduler disabled")

            if settings.PAGE_MONITOR_ENABLED:
                start_page_monitor_scheduler()
                logger.info("Page monitor scheduler started")
            else:
                logger.info("Page monitor scheduler disabled")
    except Exception as e:
        logger.warning("Background jobs không khởi động được: %s", e)
    
    yield
    
    # Shutdown — tránh treo / traceback dây chuyền khi uvicorn hủy task (Windows + --reload hay gặp)
    logger.info("Shutting down Reputa Demo...")
    try:
        if scheduler_task:
            scheduler_task.cancel()
            try:
                await asyncio.wait_for(scheduler_task, timeout=12.0)
            except asyncio.CancelledError:
                pass
            except asyncio.TimeoutError:
                logger.warning("Alert scheduler: hủy chậm sau 12s, bỏ qua.")
        if getattr(settings, "REPUTA_BACKGROUND_JOBS", True):
            if settings.AUTO_PILOT_ENABLED:
                shutdown_scheduler()
            if settings.PAGE_MONITOR_ENABLED:
                shutdown_page_monitor_scheduler()
    except Exception as e:
        logger.warning("Lỗi khi shutdown (có thể bỏ qua nếu đang dừng server): %s", e)


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=settings.APP_DESCRIPTION,
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(analyze.router, prefix=settings.API_V1_PREFIX)
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(crawl.router, prefix=settings.API_V1_PREFIX)
app.include_router(topics.router, prefix=settings.API_V1_PREFIX)
app.include_router(news.router, prefix=settings.API_V1_PREFIX)
app.include_router(statistics.router, prefix=settings.API_V1_PREFIX)
app.include_router(alerts.router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard.router, prefix=settings.API_V1_PREFIX)
app.include_router(reports.router, prefix=settings.API_V1_PREFIX)
app.include_router(url_analyzer.router, prefix=settings.API_V1_PREFIX)
app.include_router(digest.router, prefix=settings.API_V1_PREFIX)
app.include_router(page_monitor.router, prefix=settings.API_V1_PREFIX)
app.include_router(rag_chat.router, prefix=settings.API_V1_PREFIX)
from backend.api import ws_events
app.include_router(ws_events.router, prefix=settings.API_V1_PREFIX)


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Reputa Demo API",
        "version": settings.APP_VERSION,
        "docs": "/docs"
    }


@app.get("/health")
async def health():
    """Health check — không auth; kèm automation flags để xác nhận job nền."""
    bg = getattr(settings, "REPUTA_BACKGROUND_JOBS", True)
    automation = {
        "background_jobs_enabled": bool(bg),
        "alert_scheduler_enabled": bool(bg and settings.ALERT_SCHEDULE_ENABLED),
        "alert_interval_minutes": max(settings.ALERT_SCHEDULE_MINUTES, 5),
        "topic_alerts_config": internal_alert_health_snapshot(),
        "auto_pilot_enabled": bool(bg and settings.AUTO_PILOT_ENABLED),
        "auto_pilot_tick_minutes": max(1, int(settings.AUTO_PILOT_TICK_MINUTES or 5)),
        "auto_pilot_scheduler_running": auto_pilot_scheduler_running() if bg and settings.AUTO_PILOT_ENABLED else False,
        "page_monitor_enabled": bool(bg and settings.PAGE_MONITOR_ENABLED),
        "page_monitor_tick_minutes": max(1, int(settings.PAGE_MONITOR_TICK_MINUTES or 2)),
        "page_monitor_scheduler_running": page_monitor_scheduler_running() if bg and settings.PAGE_MONITOR_ENABLED else False,
        "page_monitor_last_cycle": get_page_monitor_cycle_status() if bg and settings.PAGE_MONITOR_ENABLED else None,
        "practicality": {
            "alerts": "Cần SMTP/Email hoặc Telegram (TELEGRAM_*) nếu muốn gửi cảnh báo ra ngoài; không cấu hình vẫn ghi Alert/Notification trong DB.",
            "auto_pilot": "Cần đăng nhập, tạo Topic, bật 'tự giám sát' (auto_monitor) và nguồn URL; mỗi tick crawl + ghi bài.",
            "page_monitor": "Cần thêm trang Facebook trong Page Monitor; quét theo chu kỳ, phụ thuộc cookie public/crawl4ai.",
        },
    }
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "api_v1_prefix": settings.API_V1_PREFIX,
        "automation": automation,
    }


@app.get("/internal/scheduler-status")
async def internal_scheduler_status():
    """Internal debug: runtime flags + scheduler jobs/cycle snapshot."""
    bg = bool(getattr(settings, "REPUTA_BACKGROUND_JOBS", True))
    return {
        "background_jobs_enabled": bg,
        "topic_alerts_config": internal_alert_health_snapshot(),
        "runtime_flags": {
            "REPUTA_BACKGROUND_JOBS": bg,
            "AUTO_PILOT_ENABLED": bool(settings.AUTO_PILOT_ENABLED),
            "PAGE_MONITOR_ENABLED": bool(settings.PAGE_MONITOR_ENABLED),
            "AUTO_PILOT_TICK_MINUTES": int(settings.AUTO_PILOT_TICK_MINUTES or 1),
            "PAGE_MONITOR_TICK_MINUTES": int(settings.PAGE_MONITOR_TICK_MINUTES or 2),
        },
        "auto_pilot": {
            "running": auto_pilot_scheduler_running() if bg and settings.AUTO_PILOT_ENABLED else False,
            "jobs": auto_pilot_scheduler_jobs() if bg and settings.AUTO_PILOT_ENABLED else [],
            "last_cycle": get_auto_pilot_cycle_status() if bg and settings.AUTO_PILOT_ENABLED else None,
        },
        "page_monitor": {
            "running": page_monitor_scheduler_running() if bg and settings.PAGE_MONITOR_ENABLED else False,
            "jobs": page_monitor_scheduler_jobs() if bg and settings.PAGE_MONITOR_ENABLED else [],
            "last_cycle": get_page_monitor_cycle_status() if bg and settings.PAGE_MONITOR_ENABLED else None,
        },
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.app:app",
        host="0.0.0.0",
        port=8001,
        reload=True,
    )
