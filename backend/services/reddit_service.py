"""
Reddit API (OAuth2 application-only) — đọc subreddit public + comment qua API chính thức.

Yêu cầu theo chính sách Reddit:
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` (app type *installed* hoặc *script* với client_credentials nếu được bật; ở đây dùng **client_credentials** cho app-only read public).
- `REDDIT_USER_AGENT` — bắt buộc, dạng `platform:app:version (by /u/you)` hoặc tương đương.

Tài liệu: https://github.com/reddit-archive/reddit/wiki/OAuth2
"""

from __future__ import annotations

import base64
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

from backend.config import settings

logger = logging.getLogger(__name__)

_TOKEN: dict[str, Any] = {"access_token": None, "expires_at": 0.0}


def _user_agent() -> str:
    ua = (getattr(settings, "REDDIT_USER_AGENT", None) or "").strip()
    if ua:
        return ua
    return "ReputaDemo/1.0 (page-monitor; contact=local-dev)"


def is_reddit_configured() -> bool:
    cid = (getattr(settings, "REDDIT_CLIENT_ID", None) or "").strip()
    sec = (getattr(settings, "REDDIT_CLIENT_SECRET", None) or "").strip()
    return bool(cid and sec)


def get_app_access_token() -> str | None:
    now = time.time()
    tok = _TOKEN.get("access_token")
    exp = float(_TOKEN.get("expires_at") or 0)
    if tok and now < exp - 45:
        return str(tok)

    cid = (getattr(settings, "REDDIT_CLIENT_ID", None) or "").strip()
    sec = (getattr(settings, "REDDIT_CLIENT_SECRET", None) or "").strip()
    if not cid or not sec:
        return None

    auth = base64.b64encode(f"{cid}:{sec}".encode("utf-8")).decode("ascii")
    try:
        resp = requests.post(
            "https://www.reddit.com/api/v1/access_token",
            headers={
                "Authorization": f"Basic {auth}",
                "User-Agent": _user_agent(),
            },
            data={"grant_type": "client_credentials"},
            timeout=22,
        )
        if not resp.ok:
            logger.warning("Reddit token HTTP %s: %s", resp.status_code, (resp.text or "")[:400])
            return None
        data = resp.json()
        access = data.get("access_token")
        if not access:
            return None
        ttl = int(data.get("expires_in") or 3500)
        _TOKEN["access_token"] = access
        _TOKEN["expires_at"] = now + max(120, ttl)
        return str(access)
    except Exception as e:
        logger.warning("Reddit token error: %s", e)
        return None


def _oauth_get(path: str, params: dict[str, Any] | None = None) -> Any:
    token = get_app_access_token()
    if not token:
        return None
    url = "https://oauth.reddit.com" + (path if path.startswith("/") else f"/{path}")
    try:
        r = requests.get(
            url,
            headers={"Authorization": f"bearer {token}", "User-Agent": _user_agent()},
            params=params or {},
            timeout=28,
        )
        if r.status_code == 403:
            logger.warning("Reddit forbidden %s — có thể sub private hoặc thiếu scope.", path)
            return None
        if not r.ok:
            logger.warning("Reddit GET %s -> %s %s", path, r.status_code, (r.text or "")[:300])
            return None
        return r.json()
    except Exception as e:
        logger.warning("Reddit GET %s error: %s", path, e)
        return None


def is_reddit_subreddit_url(url: str) -> bool:
    low = (url or "").lower()
    if "reddit.com" not in low:
        return False
    return bool(extract_subreddit_name(url))


def extract_subreddit_name(url: str) -> str:
    """Trả về tên sub không prefix r/ (chữ thường), hoặc rỗng."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if "reddit.com" not in host:
        return ""
    parts = [p for p in (parsed.path or "").strip("/").split("/") if p]
    if len(parts) >= 2 and parts[0].lower() == "r":
        name = parts[1].strip()
        if re.match(r"^[A-Za-z0-9_]{2,50}$", name):
            return name.lower()
    return ""


def normalize_reddit_sub_url(url: str) -> str:
    sub = extract_subreddit_name(url)
    if not sub:
        return (url or "").strip().rstrip("/")
    return f"https://www.reddit.com/r/{sub}"


def fetch_subreddit_posts(sub: str, *, limit: int = 15, sort: str = "new") -> list[dict[str, Any]]:
    sort = (sort or "new").lower()
    if sort not in ("new", "hot", "top"):
        sort = "new"
    lim = max(1, min(int(limit or 15), 25))
    data = _oauth_get(f"/r/{sub}/{sort}", {"limit": lim, "raw_json": 1})
    if not isinstance(data, dict):
        return []
    listing = data.get("data") or {}
    children = listing.get("children") or []
    out: list[dict[str, Any]] = []
    for ch in children:
        if not isinstance(ch, dict) or ch.get("kind") != "t3":
            continue
        d = ch.get("data") or {}
        rid = (d.get("id") or "").strip()
        if not rid:
            continue
        out.append(
            {
                "id": rid,
                "name": (d.get("name") or "").strip(),
                "title": (d.get("title") or "").strip(),
                "selftext": (d.get("selftext") or "").strip(),
                "permalink": (d.get("permalink") or "").strip(),
                "url": (d.get("url") or "").strip(),
                "created_utc": d.get("created_utc"),
                "num_comments": int(d.get("num_comments") or 0),
                "subreddit": (d.get("subreddit") or sub).strip().lower(),
            }
        )
    return out


def fetch_post_comments_flat(sub: str, post_id: str, *, limit: int = 40) -> list[dict[str, Any]]:
    """Trả về [{comment_text, username, like_score, created_at}, ...] — duyệt cây BL nông."""
    path = f"/r/{sub}/comments/{post_id}.json"
    data = _oauth_get(path, {"limit": min(int(limit or 40), 100), "depth": 3, "raw_json": 1})
    if not isinstance(data, list) or len(data) < 2:
        return []
    comments_root = data[1]
    if not isinstance(comments_root, dict):
        return []
    children = (comments_root.get("data") or {}).get("children") or []
    rows: list[dict[str, Any]] = []

    def _utc(ts: Any) -> datetime | None:
        if ts is None:
            return None
        try:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc)
        except Exception:
            return None

    def walk(nodes: list, depth: int) -> None:
        if depth > 8 or len(rows) >= int(limit):
            return
        for item in nodes:
            if not isinstance(item, dict):
                continue
            if item.get("kind") != "t1":
                continue
            cd = item.get("data") or {}
            body = (cd.get("body") or "").strip()
            if not body or body in ("[deleted]", "[removed]"):
                continue
            rows.append(
                {
                    "comment_text": body,
                    "username": (cd.get("author") or "").strip() or "reddit",
                    "like_score": int(cd.get("score") or 0),
                    "created_at": _utc(cd.get("created_utc")),
                }
            )
            if len(rows) >= int(limit):
                return
            rep = cd.get("replies")
            if isinstance(rep, dict):
                ch2 = (rep.get("data") or {}).get("children") or []
                walk(ch2, depth + 1)

    walk(children, 0)
    return rows[: int(limit)]
