"""
Giới hạn song song các job nặng ghi SQLite (crawl monitor, autopilot).

Thay mutex 1-slot bằng **BoundedSemaphore(N)** để nhiều nguồn có thể crawl mạng đồng thời;
ghi DB vẫn được SQLite serialize an toàn (WAL + busy_timeout).
"""
from __future__ import annotations

import os
import threading
import time

_lock_guard = threading.Lock()
_lock_acquired_at: float | None = None
_lock_owner: str = ""

# Lazy init sau khi settings load (import tránh vòng)
_max_slots: int | None = None
_sem: threading.BoundedSemaphore | None = None
_active_holders: int = 0


def _ensure_sem() -> threading.BoundedSemaphore:
    global _max_slots, _sem
    if _sem is not None:
        return _sem
    try:
        from backend.config import settings

        n = int(getattr(settings, "PAGE_MONITOR_MAX_PARALLEL_WRITES", 3) or 3)
        db_url = str(getattr(settings, "DATABASE_URL", "") or "").lower()
        if "sqlite" in db_url:
            n = 1
    except Exception:
        n = int(os.getenv("PAGE_MONITOR_MAX_PARALLEL_WRITES", "3") or 3)
    n = max(1, min(12, n))
    _max_slots = n
    _sem = threading.BoundedSemaphore(n)
    return _sem


def acquire_background_write_lock(blocking: bool = False, timeout: float | None = None, owner: str = "") -> bool:
    global _lock_acquired_at, _lock_owner, _active_holders
    sem = _ensure_sem()
    if timeout is None:
        acquired = sem.acquire(blocking=blocking)
    else:
        acquired = sem.acquire(blocking=blocking, timeout=timeout)
    if acquired:
        with _lock_guard:
            _active_holders += 1
            _lock_acquired_at = time.monotonic()
            _lock_owner = owner or threading.current_thread().name
    return acquired


def release_background_write_lock() -> None:
    global _lock_acquired_at, _lock_owner, _active_holders
    sem = _ensure_sem()
    with _lock_guard:
        if _active_holders > 0:
            _active_holders -= 1
        _lock_acquired_at = None
        _lock_owner = ""
    try:
        sem.release()
    except ValueError:
        pass


def is_background_write_locked() -> bool:
    """True khi đã dùng hết slot (không còn chỗ cho job mới non-blocking)."""
    _ensure_sem()
    with _lock_guard:
        return _active_holders >= (_max_slots or 1)


def get_background_write_lock_status() -> dict:
    sem = _ensure_sem()
    with _lock_guard:
        avail = getattr(sem, "_value", None)
        age = (time.monotonic() - _lock_acquired_at) if _lock_acquired_at is not None else 0.0
        return {
            "parallel_slots": _max_slots or 1,
            "active_holders": _active_holders,
            "semaphore_value": avail,
            "locked": _active_holders >= (_max_slots or 1),
            "owner": _lock_owner,
            "age_seconds": round(age, 2),
        }


def recover_stale_background_write_lock(max_age_seconds: float) -> bool:
    """
    Với nhiều slot, không recovery permit (tránh sai số BoundedSemaphore).
    Chế độ 1 slot (PAGE_MONITOR_MAX_PARALLEL_WRITES=1): recovery như mutex cũ.
    """
    sem = _ensure_sem()
    if (_max_slots or 1) > 1:
        return False
    with _lock_guard:
        if _active_holders < 1:
            return False
        if _lock_acquired_at is None:
            age = max_age_seconds + 1
        else:
            age = time.monotonic() - _lock_acquired_at
        if age < max_age_seconds:
            return False
        _lock_acquired_at = None
        _lock_owner = ""
        _active_holders = 0
    try:
        sem.release()
        return True
    except ValueError:
        return False
