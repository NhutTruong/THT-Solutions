"""
YouTube Data API v3 — kênh + video + bình luận (chính thức, ổn định, không scrape HTML).

Cần `YOUTUBE_API_KEY` trong môi trường / `backend/.env` (Google Cloud Console → YouTube Data API v3).
Quota mặc định 10.000 units/ngày. Chi phí tham chiếu (tài liệu Google):
`commentThreads.list` ~1 unit mỗi request; `comments.list` (replies) ~1 unit; `videos` ~1; `channels` ~1; `playlistItems` ~1.
Nhiều trang commentThreads: N trang ≈ N units, mỗi trang tối đa 100 thread.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

from backend.config import settings
from backend.utils.ai_service import analyze_sentiment

logger = logging.getLogger(__name__)

_BASE = "https://www.googleapis.com/youtube/v3"

_youtube_forbidden_open_until_ts: float = 0.0
_youtube_forbidden_logged: bool = False


def _api_key() -> str:
    return (getattr(settings, "YOUTUBE_API_KEY", None) or "").strip()


def _api_get(endpoint: str, params: dict[str, Any]) -> dict | None:
    global _youtube_forbidden_open_until_ts, _youtube_forbidden_logged
    key = _api_key()
    if not key:
        return None
    params = {**params, "key": key}
    if time.time() < _youtube_forbidden_open_until_ts:
        return None
    for attempt in range(3):
        try:
            resp = requests.get(f"{_BASE}/{endpoint}", params=params, timeout=20)
            if resp.status_code in (401, 403):
                reason = ""
                try:
                    payload = resp.json() if resp.content else {}
                    reason = (
                        (((payload or {}).get("error") or {}).get("errors") or [{}])[0].get("reason") or ""
                    )
                except Exception:
                    reason = ""

                # Không mở circuit breaker cho lỗi theo-video (vd: commentsDisabled).
                per_video_reasons = {"commentsDisabled", "disabledComments"}

                open_seconds = int(getattr(settings, "YOUTUBE_FORBIDDEN_CIRCUIT_OPEN_SECONDS", 1800) or 0)
                should_open = open_seconds > 0 and reason not in per_video_reasons

                if should_open:
                    if not _youtube_forbidden_logged:
                        logger.warning(
                            "YouTube API forbidden (%s): status=%s reason=%s — tạm ngừng gọi thêm %ss để giảm tải.",
                            endpoint,
                            resp.status_code,
                            (reason or "unknown"),
                            open_seconds,
                        )
                        _youtube_forbidden_logged = True
                    _youtube_forbidden_open_until_ts = time.time() + max(60, open_seconds)
                else:
                    logger.warning(
                        "YouTube API forbidden (%s): status=%s reason=%s",
                        endpoint,
                        resp.status_code,
                        (reason or "unknown"),
                    )
                return None
            if resp.status_code in (429, 500, 502, 503, 504):
                if attempt < 2:
                    import time as _t
                    _t.sleep(0.8 * (attempt + 1))
                    continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            if attempt >= 2:
                logger.warning("YouTube API error (%s): %s", endpoint, e)
                return None
            import time as _t
            _t.sleep(0.8 * (attempt + 1))
    return None


def extract_video_id(url: str) -> str | None:
    """Extract video ID from various YouTube URL formats."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
        host = (parsed.netloc or "").lower().replace("www.", "")
        if host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
            if "/watch" in parsed.path:
                qs = parse_qs(parsed.query)
                return (qs.get("v") or [None])[0]
            if "/shorts/" in parsed.path:
                return parsed.path.split("/shorts/")[-1].split("/")[0].split("?")[0]
        if host == "youtu.be":
            return parsed.path.lstrip("/").split("/")[0].split("?")[0]
    except Exception:
        pass
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([a-zA-Z0-9_-]{11})", url)
    return m.group(1) if m else None


def is_youtube_configured() -> bool:
    return bool(_api_key())


def is_youtube_channel_url(url: str) -> bool:
    """True nếu URL trỏ tới kênh (không phải link video đơn lẻ)."""
    low = (url or "").lower()
    if "youtube.com" not in low and "youtu.be" not in low:
        return False
    if extract_video_id(url):
        return False
    if "/channel/" in low or "/@" in low or "/c/" in low or "/user/" in low:
        return True
    path = urlparse(url).path.strip("/").split("/")
    if len(path) == 1 and path[0] and path[0] not in {"feed", "watch", "results", "playlist", "shorts"}:
        return True
    return False


def _normalize_channel_url(channel_id: str) -> str:
    return f"https://www.youtube.com/channel/{channel_id}"


def normalize_youtube_video_watch_url(video_id: str) -> str:
    vid = (video_id or "").strip()
    return f"https://www.youtube.com/watch?v={vid}" if vid else ""


def resolve_youtube_channel(url: str) -> dict[str, Any] | None:
    """
    Nhận diện kênh từ URL phổ biến, trả về metadata + uploads playlist.
    """
    raw = (url or "").strip()
    if not raw.startswith("http"):
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower().replace("www.", "")
    if "youtube.com" not in host:
        return None
    if extract_video_id(raw):
        return None

    path = (parsed.path or "").strip("/")
    parts = [p for p in path.split("/") if p]

    candidates: list[dict[str, str]] = []

    if parts and parts[0].lower() == "channel" and len(parts) >= 2 and parts[1].startswith("UC"):
        candidates.append({"id": parts[1]})
    if parts and parts[0].startswith("@"):
        handle = parts[0].lstrip("@")
        if handle:
            candidates.append({"forHandle": handle})
    if parts and parts[0].lower() == "c" and len(parts) >= 2:
        candidates.append({"forHandle": parts[1]})
    if parts and parts[0].lower() == "user" and len(parts) >= 2:
        candidates.append({"forUsername": parts[1]})
    if len(parts) == 1 and parts[0] and not parts[0].startswith("@") and parts[0].lower() not in {
        "feed", "watch", "results", "playlist", "shorts", "gaming", "premium",
    }:
        candidates.append({"forHandle": parts[0]})

    for extra in candidates:
        data = _api_get(
            "channels",
            {"part": "snippet,contentDetails", **extra},
        )
        if not data or not data.get("items"):
            continue
        item = data["items"][0]
        cid = item.get("id")
        if not cid:
            continue
        sn = item.get("snippet", {}) or {}
        thumbs = sn.get("thumbnails") or {}
        thumb = (
            (thumbs.get("high") or {}).get("url")
            or (thumbs.get("medium") or {}).get("url")
            or (thumbs.get("default") or {}).get("url")
            or ""
        )
        uploads = (item.get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads") or ""
        return {
            "channel_id": cid,
            "title": (sn.get("title") or "").strip() or cid,
            "description": (sn.get("description") or "").strip()[:2000],
            "thumbnail": thumb,
            "uploads_playlist_id": uploads,
            "normalized_channel_url": _normalize_channel_url(cid),
        }

    return None


def list_uploaded_video_ids(uploads_playlist_id: str, max_results: int = 20) -> list[str]:
    if not uploads_playlist_id:
        return []
    out: list[str] = []
    page_token: str | None = None
    while len(out) < max_results:
        batch = min(50, max_results - len(out))
        if batch <= 0:
            break
        params: dict[str, Any] = {
            "part": "snippet,contentDetails",
            "playlistId": uploads_playlist_id,
            "maxResults": batch,
        }
        if page_token:
            params["pageToken"] = page_token
        data = _api_get("playlistItems", params)
        if not data:
            break
        for it in data.get("items") or []:
            vid = (it.get("contentDetails") or {}).get("videoId") or (it.get("snippet", {}).get("resourceId") or {}).get(
                "videoId"
            )
            if vid and re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
                out.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return out[:max_results]


def _youtube_max_fetch_ceiling() -> int:
    n = int(getattr(settings, "YOUTUBE_MAX_COMMENTS_PER_VIDEO", 5000) or 5000)
    return max(100, min(10000, n))


def _youtube_scan_max_pages() -> int:
    n = int(getattr(settings, "YOUTUBE_COMMENT_SCAN_MAX_PAGES", 100) or 100)
    return max(1, min(500, n))


def _youtube_inline_sentiment_limit() -> int:
    n = int(getattr(settings, "YOUTUBE_COMMENT_INLINE_SENTIMENT_LIMIT", 120) or 120)
    return max(20, min(500, n))


def _list_comment_replies(
    parent_id: str,
    max_results: int,
    video_url: str,
) -> list[dict[str, Any]]:
    """Replies for one top-level comment (comments.list)."""
    out: list[dict[str, Any]] = []
    if not parent_id or max_results <= 0:
        return out
    page_token: str | None = None
    while len(out) < max_results:
        batch = min(100, max_results - len(out))
        if batch <= 0:
            break
        params: dict[str, Any] = {
            "part": "snippet",
            "parentId": parent_id,
            "maxResults": batch,
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token
        data = _api_get("comments", params)
        if not data:
            break
        items = data.get("items") or []
        if not items:
            break
        for item in items:
            sn = item.get("snippet", {}) or {}
            text = (sn.get("textDisplay") or "").strip()
            if len(text) < 2:
                continue
            published = sn.get("publishedAt")
            created_at = None
            if published:
                try:
                    created_at = datetime.fromisoformat(published.replace("Z", "+00:00"))
                except Exception:
                    pass
            cid = item.get("id") or ""
            out.append(
                {
                    "source": "youtube.com",
                    "article_url": video_url,
                    "comment_text": text,
                    "username": sn.get("authorDisplayName", "YouTube User"),
                    "like_count": int(sn.get("likeCount", 0) or 0),
                    "reply_count": 0,
                    "created_at": created_at,
                    "is_reply": True,
                    "youtube_comment_id": cid,
                    "parent_youtube_comment_id": parent_id,
                }
            )
            if len(out) >= max_results:
                break
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return out


def get_video_details(video_id: str, *, description_max: int = 8000) -> dict[str, Any] | None:
    data = _api_get("videos", {"part": "snippet,statistics", "id": video_id})
    if not data or not data.get("items"):
        return None
    item = data["items"][0]
    snippet = item.get("snippet", {}) or {}
    stats = item.get("statistics", {}) or {}
    thumbs = snippet.get("thumbnails") or {}
    thumb = (
        (thumbs.get("high") or {}).get("url")
        or (thumbs.get("medium") or {}).get("url")
        or (thumbs.get("default") or {}).get("url")
        or ""
    )
    return {
        "video_id": video_id,
        "title": snippet.get("title", ""),
        "channel": snippet.get("channelTitle", ""),
        "published_at": snippet.get("publishedAt"),
        "description": (snippet.get("description") or "")[: max(200, int(description_max))],
        "view_count": int(stats.get("viewCount", 0) or 0),
        "like_count": int(stats.get("likeCount", 0) or 0),
        "comment_count": int(stats.get("commentCount", 0) or 0),
        "thumbnail": thumb,
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }


def get_video_comments(
    video_id: str,
    max_results: int = 100,
    order: str = "relevance",
    *,
    fetch_replies: bool | None = None,
    sentiment_model_key: str | None = None,
    compute_sentiment: bool = True,
) -> list[dict[str, Any]]:
    """
    Bình luận top-level qua commentThreads.list (API chính thức), pagination đầy đủ.
    Trần tổng lượng lấy = min(YOUTUBE_COMMENT_MAX_FETCH, max_results).
    Tuỳ chọn: phản hồi qua comments.list (parentId) khi YOUTUBE_FETCH_REPLIES hoặc fetch_replies=True.
    Sentiment: tối đa YOUTUBE_COMMENT_INLINE_SENTIMENT_LIMIT dòng đầu (ML), còn lại neutral (0.5).
    """
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    if not bool(getattr(settings, "YOUTUBE_FETCH_COMMENTS_ENABLED", True)):
        return []
    ceiling = _youtube_max_fetch_ceiling()
    max_pages = _youtube_scan_max_pages()
    want = max(1, min(ceiling, int(max_results)))
    inline_cap = _youtube_inline_sentiment_limit() if compute_sentiment else 0

    ord_raw = (order or "relevance").strip().lower()
    ord_api = ord_raw if ord_raw in ("relevance", "time") else "relevance"

    do_replies = (
        fetch_replies
        if fetch_replies is not None
        else bool(getattr(settings, "YOUTUBE_FETCH_REPLIES", False))
    )
    extra_reply_cap = max(0, min(500, int(getattr(settings, "YOUTUBE_REPLY_EXTRA_CAP", 150) or 150)))
    max_parents = max(0, min(100, int(getattr(settings, "YOUTUBE_REPLY_MAX_PARENTS", 25) or 25)))
    max_per_parent = max(1, min(100, int(getattr(settings, "YOUTUBE_REPLY_MAX_PER_PARENT", 80) or 80)))

    comments: list[dict[str, Any]] = []
    page_token: str | None = None

    pages_scanned = 0
    while len(comments) < want and pages_scanned < max_pages:
        pages_scanned += 1
        page_size = min(100, want - len(comments))
        params: dict[str, Any] = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": page_size,
            "order": ord_api,
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token
        data = _api_get("commentThreads", params)
        if not data:
            break
        items = data.get("items") or []
        if not items:
            break
        for item in items:
            tl = item.get("snippet", {}).get("topLevelComment", {}) or {}
            top = tl.get("snippet", {}) or {}
            top_id = tl.get("id") or ""
            text = (top.get("textDisplay") or "").strip()
            if len(text) < 2:
                continue
            published = top.get("publishedAt")
            created_at = None
            if published:
                try:
                    created_at = datetime.fromisoformat(published.replace("Z", "+00:00"))
                except Exception:
                    pass
            comments.append(
                {
                    "source": "youtube.com",
                    "article_url": video_url,
                    "comment_text": text,
                    "username": top.get("authorDisplayName", "YouTube User"),
                    "like_count": int(top.get("likeCount", 0) or 0),
                    "reply_count": int(item.get("snippet", {}).get("totalReplyCount", 0) or 0),
                    "created_at": created_at,
                    "is_reply": False,
                    "youtube_comment_id": top_id,
                    "parent_youtube_comment_id": None,
                    "sentiment": "neutral",
                    "sentiment_score": 0.5,
                }
            )
            if len(comments) >= want:
                break
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    hard_cap = min(ceiling, want + (extra_reply_cap if do_replies else 0))

    if do_replies and comments and len(comments) < hard_cap and max_parents > 0:
        with_replies = [c for c in comments if int(c.get("reply_count") or 0) > 0 and c.get("youtube_comment_id")]
        with_replies.sort(key=lambda x: int(x.get("reply_count") or 0), reverse=True)
        slots = hard_cap - len(comments)
        for parent in with_replies[:max_parents]:
            if slots <= 0 or len(comments) >= hard_cap:
                break
            pid = str(parent.get("youtube_comment_id") or "").strip()
            if not pid:
                continue
            take = min(max_per_parent, slots)
            rels = _list_comment_replies(pid, take, video_url)
            for r in rels:
                comments.append(r)
                slots -= 1
                if slots <= 0 or len(comments) >= hard_cap:
                    break

    comments = comments[:hard_cap]

    if compute_sentiment:
        for i, row in enumerate(comments):
            text = (row.get("comment_text") or "").strip()
            if i < inline_cap and text:
                sentiment_data = analyze_sentiment(text[:256], model_key=sentiment_model_key)
                row["sentiment"] = sentiment_data.get("label", "neutral")
                row["sentiment_score"] = sentiment_data.get("score", 0.5)
            else:
                row["sentiment"] = "neutral"
                row["sentiment_score"] = 0.5

    return comments


def search_videos(query: str, max_results: int = 10, order: str = "relevance") -> list[dict[str, Any]]:
    data = _api_get(
        "search",
        {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": min(max_results, 25),
            "order": order,
            "relevanceLanguage": "vi",
            "regionCode": "VN",
        },
    )
    if not data:
        return []
    results: list[dict[str, Any]] = []
    for item in data.get("items", []):
        vid = item.get("id", {}).get("videoId")
        snippet = item.get("snippet", {})
        if not vid:
            continue
        results.append(
            {
                "video_id": vid,
                "title": snippet.get("title", ""),
                "channel": snippet.get("channelTitle", ""),
                "published_at": snippet.get("publishedAt"),
                "thumbnail": (snippet.get("thumbnails") or {}).get("medium", {}).get("url", ""),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
        )
    return results


def search_and_collect(
    query: str,
    max_videos: int = 5,
    comments_per_video: int = 20,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    videos = search_videos(query, max_results=max_videos)
    all_comments: list[dict[str, Any]] = []
    enriched_videos: list[dict[str, Any]] = []

    for v in videos:
        vid = v["video_id"]
        details = get_video_details(vid)
        if details:
            enriched_videos.append(details)
        else:
            enriched_videos.append(v)
        comments = get_video_comments(vid, max_results=comments_per_video)
        all_comments.extend(comments)

    return enriched_videos, all_comments
