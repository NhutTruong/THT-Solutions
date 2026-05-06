"""
Facebook Graph API — tùy chọn, ổn định cho Page **bạn quản trị** (Page Access Token).

Graph không thay thế crawl HTML cho mọi fanpage công khai: chỉ trả dữ liệu theo quyền token.
Cấu hình: FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN (+ FACEBOOK_GRAPH_API_VERSION) trong backend/.env.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Any

import requests

from backend.config import settings

logger = logging.getLogger(__name__)


def _version() -> str:
    v = (getattr(settings, "FACEBOOK_GRAPH_API_VERSION", None) or "v21.0").strip().lstrip("/")
    return v if v.startswith("v") else f"v{v}"


def _token() -> str:
    return (getattr(settings, "FACEBOOK_GRAPH_PAGE_ACCESS_TOKEN", None) or "").strip()


def is_facebook_graph_configured() -> bool:
    return bool(_token())


def graph_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """GET graph.facebook.com/{version}/{path} — path không có leading slash."""
    tok = _token()
    if not tok:
        return None
    path = path.lstrip("/")
    q = {**(params or {}), "access_token": tok}
    url = f"https://graph.facebook.com/{_version()}/{path}"
    try:
        r = requests.get(url, params=q, timeout=25)
        data = r.json()
        if r.status_code >= 400:
            err = (data or {}).get("error") or {}
            logger.warning(
                "Graph API %s %s: %s",
                r.status_code,
                path,
                err.get("message") or data,
            )
            return None
        return data if isinstance(data, dict) else None
    except Exception as e:
        logger.warning("Graph API request failed path=%s: %s", path, e)
        return None


def get_page_context_from_token() -> dict[str, Any] | None:
    """Với Page Access Token, /me chính là Page."""
    data = graph_get("me", {"fields": "id,name,username,link"})
    if not data or not data.get("id"):
        return None
    return {
        "id": str(data["id"]).strip(),
        "name": (data.get("name") or "").strip(),
        "username": (data.get("username") or "").strip(),
        "link": (data.get("link") or "").strip(),
    }


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _graph_allowed_slug_set() -> set[str]:
    raw = (getattr(settings, "FACEBOOK_GRAPH_ALLOWED_SLUGS", None) or "").strip()
    return {re.sub(r"[^a-z0-9]", "", x.strip().lower()) for x in raw.split(",") if x.strip()}


def _slug_matches_page(slug: str, ctx: dict[str, Any]) -> bool:
    """Slug khớp Page từ token; hoặc nằm trong FACEBOOK_GRAPH_ALLOWED_SLUGS / RELAX_SLUG_MATCH."""
    s = (slug or "").strip().strip("/").lower()
    if s.startswith("groups/") or "profile.php" in s:
        return False
    if "/" in s:
        s = s.split("/")[-1]
    slug_compact = _norm_key(s)

    allowed = _graph_allowed_slug_set()
    if allowed and slug_compact in allowed:
        return True
    if getattr(settings, "FACEBOOK_GRAPH_RELAX_SLUG_MATCH", False):
        return True

    un = (ctx.get("username") or "").strip()
    if un and slug_compact == _norm_key(un):
        return True
    if un and s.lower() == un.lower():
        return True
    nm = (ctx.get("name") or "").strip()
    if nm and slug_compact == _norm_key(nm):
        return True
    if not un:
        return True
    return False


def _extract_story_numeric_from_post_url(url: str) -> str | None:
    u = (url or "").strip()
    if not u:
        return None
    m = re.search(r"[?&]story_fbid=(\d+)", u, re.I)
    if m:
        return m.group(1)
    m = re.search(r"/posts/(\d{6,})", u, re.I)
    if m:
        return m.group(1)
    m = re.search(r"/permalink/(\d{6,})", u, re.I)
    if m:
        return m.group(1)
    m = re.search(r"/videos/(\d{6,})", u, re.I)
    if m:
        return m.group(1)
    return None


def build_graph_object_id_for_post(post_url: str, page_numeric_id: str) -> str | None:
    pid = (page_numeric_id or "").strip()
    sid = _extract_story_numeric_from_post_url(post_url)
    if not pid or not sid:
        return None
    return f"{pid}_{sid}"


def _append_comment_rows(items: list[dict], out: list[dict[str, Any]], limit: int) -> bool:
    """Trả True nếu đã đủ limit."""
    for it in items:
        msg = (it.get("message") or "").strip()
        if len(msg) < 2:
            continue
        frm = it.get("from") or {}
        uname = (frm.get("name") or "").strip() or "Facebook"
        ts = it.get("created_time")
        created_at = None
        if ts:
            try:
                created_at = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            except Exception:
                created_at = None
        out.append(
            {
                "comment_text": msg[:2000],
                "username": uname[:255],
                "like_count": int(it.get("like_count") or 0),
                "reply_count": int(it.get("comment_count") or 0),
                "created_at": created_at,
            }
        )
        if len(out) >= limit:
            return True
    return False


def fetch_comments_for_object(
    object_id: str,
    *,
    limit: int = 80,
    max_pages: int = 4,
) -> list[dict[str, Any]]:
    """Dict tương thích merge_facebook_comment_lists."""
    out: list[dict[str, Any]] = []
    path = f"{object_id}/comments"
    params: dict[str, Any] = {
        "fields": "from,message,created_time,like_count,comment_count",
        "limit": min(100, max(10, limit)),
    }
    next_url: str | None = None
    pages = 0
    while len(out) < limit and pages < max_pages:
        if next_url:
            try:
                r = requests.get(next_url, timeout=25)
                data = r.json() if r.ok else {}
            except Exception:
                break
        else:
            data = graph_get(path, params) or {}
        pages += 1
        if not isinstance(data, dict):
            break
        if _append_comment_rows(data.get("data") or [], out, limit):
            return out
        next_url = (data.get("paging") or {}).get("next")
        if not next_url:
            break
    return out[:limit]


def fetch_post_message(object_id: str) -> str:
    data = graph_get(object_id, {"fields": "message,permalink_url,created_time"})
    if not data:
        return ""
    return (data.get("message") or "").strip()


def try_discover_posts_via_graph(
    page_slug: str,
    max_posts: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from backend.services.page_monitor_service import _extract_fb_post_id, _normalize_discovered_post_url

    meta: dict[str, Any] = {"note": "", "duration_ms": 0.0}
    if not is_facebook_graph_configured():
        return [], meta
    slug = (page_slug or "").strip()
    if slug.startswith("groups/") or "profile.php" in slug.lower():
        meta["note"] = "graph_skip_unsupported_slug"
        return [], meta
    t0 = time.monotonic()
    ctx = get_page_context_from_token()
    if not ctx:
        meta["note"] = "graph_me_failed"
        meta["duration_ms"] = round((time.monotonic() - t0) * 1000, 1)
        return [], meta
    if not _slug_matches_page(slug, ctx):
        logger.info(
            "Graph discover: slug %s không khớp Page từ token (%s / @%s) — bỏ qua Graph.",
            slug,
            ctx.get("name"),
            ctx.get("username"),
        )
        meta["note"] = "graph_slug_mismatch"
        meta["duration_ms"] = round((time.monotonic() - t0) * 1000, 1)
        return [], meta

    page_id = ctx["id"]
    posts: list[dict[str, Any]] = []
    path = f"{page_id}/feed"
    params: dict[str, Any] = {
        "fields": "id,message,permalink_url,created_time",
        "limit": min(50, max(5, max_posts + 5)),
    }
    next_url: str | None = None
    pages = 0
    while len(posts) < max_posts and pages < 8:
        if next_url:
            try:
                r = requests.get(next_url, timeout=25)
                chunk = r.json() if r.ok else {}
            except Exception:
                break
            data = chunk if isinstance(chunk, dict) else {}
        else:
            data = graph_get(path, params) or {}
        pages += 1
        for it in data.get("data") or []:
            perm = (it.get("permalink_url") or "").strip()
            oid = (it.get("id") or "").strip()
            if not perm and oid and "_" in oid:
                a, b = oid.split("_", 1)
                perm = f"https://www.facebook.com/{a}/posts/{b}"
            if not perm:
                continue
            norm = _normalize_discovered_post_url(perm)
            fb_id = _extract_fb_post_id(norm)
            posts.append(
                {
                    "post_url": norm,
                    "fb_post_id": fb_id,
                    "snippet": ((it.get("message") or "").strip())[:400],
                    "author_name": (ctx.get("name") or "")[:255],
                }
            )
            if len(posts) >= max_posts:
                break
        if len(posts) >= max_posts:
            break
        next_url = (data.get("paging") or {}).get("next")
        if not next_url:
            break

    meta["duration_ms"] = round((time.monotonic() - t0) * 1000, 1)
    meta["note"] = f"graph_ok_{len(posts)}"
    if posts:
        logger.info("Graph API: discover %s posts slug=%s (%.0fms)", len(posts), page_slug, meta["duration_ms"])
    return posts, meta


def try_fetch_comments_and_message_for_post_url(
    post_url: str,
    *,
    cap: int = 50,
) -> tuple[str, list[dict[str, Any]]]:
    """(message, comments) cho một URL bài (cùng Page với token)."""
    if not is_facebook_graph_configured():
        return "", []
    ctx = get_page_context_from_token()
    if not ctx:
        return "", []
    oid = build_graph_object_id_for_post(post_url, ctx["id"])
    if not oid:
        return "", []
    msg = fetch_post_message(oid)[:8000]
    comments = fetch_comments_for_object(oid, limit=cap, max_pages=4)
    if comments:
        logger.info("Graph API: %s comments object=%s…", len(comments), oid[:28])
    return msg, comments
