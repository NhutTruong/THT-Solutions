"""
Trạng thái runtime cho giám sát fanpage (tạm dừng quét tự động — không cần sửa .env).
"""
from __future__ import annotations

import json
import logging

from backend.config import REPO_ROOT

logger = logging.getLogger("page_monitor_runtime")

_STATE_PATH = REPO_ROOT / "data" / "page_monitor_scheduler.json"


def _ensure_parent() -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)


def is_auto_crawl_paused() -> bool:
    """True = scheduler không chạy chu kỳ quét (manual refresh vẫn được)."""
    if not _STATE_PATH.exists():
        return False
    try:
        data = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return bool(data.get("paused"))
    except Exception as e:
        logger.warning("Không đọc được %s: %s", _STATE_PATH, e)
        return False


def set_auto_crawl_paused(paused: bool) -> None:
    _ensure_parent()
    _STATE_PATH.write_text(
        json.dumps({"paused": paused}, ensure_ascii=False, indent=0),
        encoding="utf-8",
    )
