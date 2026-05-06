from __future__ import annotations

import asyncio
import logging
from typing import Optional

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import SessionLocal
from backend.models import User
from backend.services.topic_alert_engine import (
    alert_effective_min_count,
    evaluate_topic_alerts,
    internal_alert_health_snapshot,
)

logger = logging.getLogger(__name__)

_last_cycle_log_ts: float = 0.0


def _check_topic_alerts(
    db: Session,
    user: User,
    days: int,
    min_count: int,
    spike_ratio: float,
) -> int:
    count, diag = evaluate_topic_alerts(
        db,
        user,
        days=days,
        min_count=min_count,
        spike_ratio=spike_ratio,
        persist=True,
        log_reasons=False,
    )
    silenced = sum(1 for d in diag if d.get("silence_reason"))
    if logger.isEnabledFor(logging.DEBUG):
        for d in diag:
            if d.get("silence_reason"):
                logger.debug(
                    "[alert-scheduler] user=%s topic=%s reason=%s",
                    user.id,
                    d.get("topic_id"),
                    (d.get("silence_reason") or "")[:160],
                )
    else:
        logger.debug(
            "[alert-scheduler] user=%s alerted=%s silent_topics=%s",
            user.id,
            count,
            silenced,
        )
    return count


async def run_alert_scheduler() -> None:
    if not settings.ALERT_SCHEDULE_ENABLED:
        return

    interval = max(settings.ALERT_SCHEDULE_MINUTES, 5)
    global _last_cycle_log_ts
    import time as _time

    while True:
        db: Optional[Session] = None
        total_alerted = 0
        users_n = 0
        try:
            db = SessionLocal()
            snap = internal_alert_health_snapshot()
            users = db.query(User).filter(User.is_active == True).all()  # noqa: E712
            users_n = len(users)
            mc = alert_effective_min_count(scheduler=True)
            days = settings.ALERT_SCHEDULE_DAYS
            spike = settings.ALERT_SCHEDULE_SPIKE_RATIO
            for user in users:
                try:
                    total_alerted += _check_topic_alerts(
                        db=db,
                        user=user,
                        days=days,
                        min_count=mc,
                        spike_ratio=spike,
                    )
                except Exception as u_exc:
                    logger.warning("[alert-scheduler] user=%s: %s", user.id, u_exc)

            now = _time.monotonic()
            if now - _last_cycle_log_ts >= 600:
                logger.info(
                    "[alert-scheduler] cycle users=%s topics_alert_created=%s min_count=%s days=%s "
                    "preview=%s bg_jobs=%s",
                    users_n,
                    total_alerted,
                    mc,
                    days,
                    snap.get("alert_preview_mode"),
                    snap.get("background_jobs_enabled"),
                )
                _last_cycle_log_ts = now
            elif total_alerted > 0:
                logger.info(
                    "[alert-scheduler] alerted=%s (users=%s, min_count=%s)",
                    total_alerted,
                    users_n,
                    mc,
                )
        except Exception as e:
            logger.warning("[alert-scheduler] cycle error: %s", e)
        finally:
            if db is not None:
                db.close()
        await asyncio.sleep(interval * 60)
