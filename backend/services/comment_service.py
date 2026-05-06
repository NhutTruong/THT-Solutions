from __future__ import annotations

import difflib
import json
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from backend.config import settings
from backend.utils.ai_service import analyze_sentiment
from backend.utils.text_processing import normalize_unicode, strip_html, content_hash


def _extract_article_id_from_url(url: str) -> str | None:
    match = re.search(r"-(\d{6,})\.html?", url, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    numbers = re.findall(r"(\d{6,})", url)
    if numbers:
        return numbers[-1]
    return None


def _extract_article_id_from_html(html: str) -> str | None:
    if not html:
        return None
    patterns = [
        r"object_id\"?\s*[:=]\s*\"?(\d{6,})",
        r"objectId\"?\s*[:=]\s*\"?(\d{6,})",
        r"article_id\"?\s*[:=]\s*\"?(\d{6,})",
        r"newsid\"?\s*[:=]\s*\"?(\d{6,})",
        r"data-object-id=\"(\d{6,})\"",
        r"data-objectid=\"(\d{6,})\"",
    ]
    for pattern in patterns:
        match = re.search(pattern, html)
        if match:
            return match.group(1)
    numbers = re.findall(r"(\d{6,})", html)
    if not numbers:
        return None
    numbers.sort(key=len, reverse=True)
    return numbers[0]


def _fetch_json(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    base_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
    }
    if headers:
        base_headers.update(headers)
    resp = requests.get(url, headers=base_headers, params=params, timeout=15)
    resp.raise_for_status()
    try:
        return resp.json()
    except Exception:
        try:
            return json.loads(resp.text)
        except Exception:
            return {}


def _extract_comment_items(payload: Any) -> list[dict[str, Any]]:
    if not payload:
        return []
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    data_blob = payload.get("Data") or payload.get("data")
    if isinstance(data_blob, str) and data_blob.strip():
        try:
            parsed = json.loads(data_blob)
            extracted = _extract_comment_items(parsed)
            if extracted:
                return extracted
        except Exception:
            pass
    for key in (
        "data",
        "Data",
        "comments",
        "items",
        "list",
        "comment_list",
        "commentList",
        "commentlist",
        "listComment",
        "list_comment",
    ):
        data = payload.get(key)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for inner in (
                "comments",
                "items",
                "list",
                "data",
                "comment_list",
                "commentList",
                "commentlist",
                "listComment",
                "list_comment",
            ):
                inner_data = data.get(inner)
                if isinstance(inner_data, list):
                    return inner_data
                if isinstance(inner_data, dict):
                    nested = _extract_comment_items(inner_data)
                    if nested:
                        return nested
        if isinstance(data, str) and data.strip():
            try:
                parsed = json.loads(data)
                extracted = _extract_comment_items(parsed)
                if extracted:
                    return extracted
            except Exception:
                continue
    # Recursive search for list of dicts that look like comments
    for value in payload.values():
        if isinstance(value, dict):
            nested = _extract_comment_items(value)
            if nested:
                return nested
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value
    return []


def _normalize_comment(raw: dict[str, Any]) -> dict[str, Any]:
    text = raw.get("comment") or raw.get("content") or raw.get("message") or raw.get("text") or ""
    text = normalize_unicode(strip_html(str(text)))
    created = raw.get("created_at") or raw.get("createdAt") or raw.get("time") or raw.get("publish_time")
    created_at = None
    if isinstance(created, (int, float)):
        created_at = datetime.utcfromtimestamp(int(created))
    elif isinstance(created, str) and created:
        try:
            created_at = datetime.fromisoformat(created)
        except Exception:
            created_at = None
    like_count = raw.get("like_count") or raw.get("likes") or raw.get("like")
    reply_count = raw.get("reply_count") or raw.get("reply") or raw.get("replyCount")
    username = (
        raw.get("username")
        or raw.get("user_name")
        or raw.get("userName")
        or raw.get("full_name")
        or raw.get("fullName")
        or raw.get("name")
        or raw.get("sender_fullname")
        or raw.get("sender_full_name")
        or raw.get("user")
        or raw.get("nickname")
        or "Ẩn danh"
    )
    return {
        "comment_text": text,
        "created_at": created_at,
        "like_count": int(like_count or 0),
        "reply_count": int(reply_count or 0),
        "username": str(username) if username else "Ẩn danh",
    }


def _tuoitre_templates() -> list[str]:
    templates = []
    if settings.TUOITRE_COMMENT_API:
        templates.append(settings.TUOITRE_COMMENT_API)
    templates.extend([
        "https://tuoitre.vn/api/comment?object_id={article_id}&object_type=1&limit={limit}&offset={offset}",
        "https://tuoitre.vn/api/comment?object_id={article_id}&limit={limit}&offset={offset}",
    ])
    return list(dict.fromkeys(templates))


def _vnexpress_templates() -> list[str]:
    templates = []
    if settings.VNEXPRESS_COMMENT_API:
        templates.append(settings.VNEXPRESS_COMMENT_API)
    templates.extend([
        "https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1000000&limit={limit}&offset={offset}",
        "https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1003159&limit={limit}&offset={offset}",
        "https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1&limit={limit}&offset={offset}",
    ])
    return list(dict.fromkeys(templates))


def _resolve_article_id(article_url: str) -> str | None:
    article_id = _extract_article_id_from_url(article_url)
    if article_id:
        return article_id
    try:
        resp = requests.get(
            article_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=15,
        )
        resp.raise_for_status()
        return _extract_article_id_from_html(resp.text)
    except Exception:
        return None


def crawl_tuoitre_comments(article_url: str, limit: int = 50) -> list[dict[str, Any]]:
    article_id = _resolve_article_id(article_url)
    if not article_id:
        return []
    app_key = getattr(settings, "TUOITRE_COMMENT_APP_KEY", "")
    if app_key:
        try:
            payload = _fetch_json(
                "https://id.tuoitre.vn/api/getlist-comment.api",
                params={
                    "pageindex": 1,
                    "pagesize": limit,
                    "objId": article_id,
                    "objType": 1,
                    "sort": 1,
                    "appKey": app_key,
                },
                headers={
                    "Origin": "https://tuoitre.vn",
                    "Referer": article_url,
                },
            )
            items = _extract_comment_items(payload)
            if items:
                results = []
                for raw in items[:limit]:
                    norm = _normalize_comment(raw)
                    if not norm["comment_text"]:
                        continue
                    sentiment = analyze_sentiment(norm["comment_text"])
                    results.append(
                        {
                            "source": "tuoitre",
                            "article_url": article_url,
                            "comment_text": norm["comment_text"],
                            "username": norm.get("username", "Ẩn danh"),
                            "like_count": norm["like_count"],
                            "reply_count": norm["reply_count"],
                            "created_at": norm["created_at"],
                            "sentiment": sentiment.get("label", "neutral"),
                            "sentiment_score": sentiment.get("score", 0.5),
                        }
                    )
                if results:
                    return results
        except Exception:
            pass
    templates = _tuoitre_templates()
    for template in templates:
        try:
            url = template.format(article_id=article_id, limit=limit, offset=0)
            payload = _fetch_json(
                url,
                headers={
                    "Origin": "https://tuoitre.vn",
                    "Referer": article_url,
                },
            )
            items = _extract_comment_items(payload)
            if not items:
                continue
            results = []
            for raw in items[:limit]:
                norm = _normalize_comment(raw)
                if not norm["comment_text"]:
                    continue
                sentiment = analyze_sentiment(norm["comment_text"])
                results.append(
                    {
                        "source": "tuoitre",
                        "article_url": article_url,
                        "comment_text": norm["comment_text"],
                            "username": norm.get("username", "Ẩn danh"),
                        "like_count": norm["like_count"],
                        "reply_count": norm["reply_count"],
                        "created_at": norm["created_at"],
                        "sentiment": sentiment.get("label", "neutral"),
                        "sentiment_score": sentiment.get("score", 0.5),
                    }
                )
            if results:
                return results
        except Exception:
            continue
    return []


def crawl_vnexpress_comments(article_url: str, limit: int = 50) -> list[dict[str, Any]]:
    article_id = _resolve_article_id(article_url)
    if not article_id:
        return []
    templates = _vnexpress_templates()
    for template in templates:
        try:
            url = template.format(article_id=article_id, limit=limit, offset=0)
            payload = _fetch_json(
                url,
                headers={
                    "Origin": "https://vnexpress.net",
                    "Referer": article_url,
                },
            )
            items = _extract_comment_items(payload)
            if not items:
                continue
            results = []
            for raw in items[:limit]:
                norm = _normalize_comment(raw)
                if not norm["comment_text"]:
                    continue
                sentiment = analyze_sentiment(norm["comment_text"])
                results.append(
                    {
                        "source": "vnexpress",
                        "article_url": article_url,
                        "comment_text": norm["comment_text"],
                            "username": norm.get("username", "Ẩn danh"),
                        "like_count": norm["like_count"],
                        "reply_count": norm["reply_count"],
                        "created_at": norm["created_at"],
                        "sentiment": sentiment.get("label", "neutral"),
                        "sentiment_score": sentiment.get("score", 0.5),
                    }
                )
            if results:
                return results
        except Exception:
            continue
    return []


def _dantri_templates() -> list[str]:
    templates = []
    # Dantri's comment API endpoints (sometimes changes)
    templates.extend([
        "https://dantri.com.vn/api/comment/listByNews/{article_id}",
        "https://dantri.com.vn/api/comments?news_id={article_id}",
    ])
    return list(dict.fromkeys(templates))


def crawl_dantri_comments(article_url: str, limit: int = 50) -> list[dict[str, Any]]:
    article_id = _resolve_article_id(article_url)
    if not article_id:
        return []
    templates = _dantri_templates()
    for template in templates:
        try:
            url = template.format(article_id=article_id, limit=limit, offset=0)
            payload = _fetch_json(
                url,
                headers={
                    "Origin": "https://dantri.com.vn",
                    "Referer": article_url,
                },
            )
            items = _extract_comment_items(payload)
            if not items:
                continue
            results = []
            for raw in items[:limit]:
                norm = _normalize_comment(raw)
                if not norm["comment_text"]:
                    continue
                sentiment = analyze_sentiment(norm["comment_text"])
                results.append(
                    {
                        "source": "dantri",
                        "article_url": article_url,
                        "comment_text": norm["comment_text"],
                        "username": norm.get("username", "Ẩn danh"),
                        "like_count": norm["like_count"],
                        "reply_count": norm["reply_count"],
                        "created_at": norm["created_at"],
                        "sentiment": sentiment.get("label", "neutral"),
                        "sentiment_score": sentiment.get("score", 0.5),
                    }
                )
            if results:
                return results
        except Exception:
            continue
    return []


def crawl_thanhnien_comments(article_url: str, limit: int = 50) -> list[dict[str, Any]]:
    """Crawl bình luận từ Thanh Niên Online."""
    article_id = _resolve_article_id(article_url)
    if not article_id:
        return []
    templates = [
        "https://thanhnien.vn/api/comment?objectId={article_id}&objectType=1&limit={limit}&offset={offset}",
        "https://thanhnien.vn/api/comments/{article_id}?limit={limit}&offset={offset}",
    ]
    for template in templates:
        try:
            url = template.format(article_id=article_id, limit=limit, offset=0)
            payload = _fetch_json(
                url,
                headers={
                    "Origin": "https://thanhnien.vn",
                    "Referer": article_url,
                },
            )
            items = _extract_comment_items(payload)
            if not items:
                continue
            results = []
            for raw in items[:limit]:
                norm = _normalize_comment(raw)
                if not norm["comment_text"]:
                    continue
                sentiment = analyze_sentiment(norm["comment_text"])
                results.append(
                    {
                        "source": "thanhnien",
                        "article_url": article_url,
                        "comment_text": norm["comment_text"],
                        "username": norm.get("username", "Ẩn danh"),
                        "like_count": norm["like_count"],
                        "reply_count": norm["reply_count"],
                        "created_at": norm["created_at"],
                        "sentiment": sentiment.get("label", "neutral"),
                        "sentiment_score": sentiment.get("score", 0.5),
                    }
                )
            if results:
                return results
        except Exception:
            continue
    return []


def _clean_fb_emoji(text: str) -> str:
    """Strip markdown emoji images to just the emoji alt-text, remove SVG/data images."""
    text = re.sub(r'!\[([^\]]*)\]\(https?://static\.xx\.fbcdn\.net/images/emoji[^\)]*\)', r'\1', text)
    text = re.sub(r'!\[\]\(data:image/svg\+xml[^\)]*\)', '', text)
    text = re.sub(r'!\[\]\(https?://[^\)]+\)', '', text)
    text = re.sub(r'!\[[^\]]*\]\(https?://scontent[^\)]*\)', '', text)
    return text.strip()


# Comprehensive noise filter for Facebook UI elements (EN + VI)
_FB_NOISE_LINES = {
    "like", "reply", "share", "comment", "follow", "most relevant",
    "all reactions:", "view 1 reply", "view more replies",
    "view all replies", "top fan", "author", "facebook", "log in",
    "forgotten account?", "all comments", "see more", "sign up",
    "create account", "create new account", "open app", "use the facebook app",
    # Vietnamese UI
    "đăng nhập", "đăng ký", "đăng xuất", "tạo tài khoản", "tạo tài khoản mới",
    "mở ứng dụng", "sử dụng ứng dụng facebook", "quên tài khoản",
    "trình duyệt được hỗ trợ", "nhấn để sử dụng trình duyệt được hỗ trợ",
    "xem thêm", "chia sẻ", "bình luận", "thích", "trả lời",
    "phản hồi", "gửi", "tiếp tục", "trang chủ", "thông báo",
    "video", "marketplace", "watch", "groups", "gaming",
    "gì", "xem", "mở", "tải", "cài đặt",
}

_FB_NOISE_SUBSTRINGS = [
    "sử dụng ứng dụng", "trình duyệt được hỗ trợ", "đã gửi",
    "tạo tài khoản", "đăng nhập", "đăng ký", "quên mật khẩu",
    "forgotten your password", "create new account", "open app",
    "supported browser", "use the facebook", "nhấn để sử dụng",
    "facebook.com", "log in or sign up", "see more on facebook",
    # Login wall English UI
    "explore the things you love", "log in to facebook", "sign up for facebook",
    "email address or mobile", "email or phone", "password",
    "create a page", "forgotten password", "forgot password",
    "connect with friends", "share what", "keep up with",
    "recent login", "meta © 2", "meta platforms",
    # Tiếng Việt — form đăng nhập (hay bị nhận nhầm là bình luận)
    "email hoặc số di động", "email hoặc số điện thoại", "số điện thoại hoặc email",
    "nhập mật khẩu", "quên mật khẩu", "tạo tài khoản mới",
]

_FB_NOISE_PREFIX = ("view all ", "view ", "see ", "* [", "![](", "xem thêm", "xem tất cả")
_FB_TIMESTAMP_RE = re.compile(r'^\s*\*?\s*\[?(\d+[mhd])\]?')


def _is_fb_noise(line: str) -> bool:
    low = line.lower().strip()
    if not low:
        return True
    if low in _FB_NOISE_LINES:
        return True
    if any(low.startswith(p) for p in _FB_NOISE_PREFIX):
        return True
    if any(sub in low for sub in _FB_NOISE_SUBSTRINGS):
        return True
    if _FB_TIMESTAMP_RE.match(line):
        return True
    if re.match(r'^\d{1,5}$', low):
        return True
    if low.startswith("![](") or low.startswith("#"):
        return True
    # Very short single-word lines are almost always UI noise
    if len(low) <= 3:
        return True
    return False


def is_fb_login_placeholder_text(text: str) -> bool:
    """
    Label ô nhập form đăng nhập Facebook (VN/EN) — không phải nội dung bình luận thật.
    """
    if not text:
        return False
    t = text.strip().lower()
    if len(t) <= 72:
        exact = {
            "mật khẩu", "password", "email hoặc số di động", "email hoặc số điện thoại",
            "email address or mobile number", "email address or mobile",
            "email or phone number", "email or phone", "số điện thoại hoặc email",
        }
        if t in exact:
            return True
    if any(
        p in t
        for p in (
            "email hoặc số di động",
            "email hoặc số điện thoại",
            "nhập mật khẩu",
            "forgotten password",
            "forgot password",
            "log in to facebook",
        )
    ):
        return True
    if "mật khẩu" in t and len(t) < 55:
        return True
    return False


def _is_fb_login_wall_content(text: str) -> bool:
    """Check if the entire text is a Facebook login wall (not real post content)."""
    if not text:
        return False
    # Đã có cấu trúc bình luận trong markdown/HTML → không coi là tường đăng nhập thuần
    if "comment_id=" in text or "data-sigil=" in text.lower():
        return False
    # Trang bài/feed crawl được thường rất dài — gần như không phải trang login thuần (1 form)
    if len(text) > 8000:
        return False
    if text.count("](") > 30 or text.count("facebook.com") > 25:
        return False
    lower = text.lower()
    # Form đăng nhập tiếng Việt (2 ô) — chắc chắn là wall
    if "email hoặc số di động" in lower and "mật khẩu" in lower:
        return True
    if "email hoặc số điện thoại" in lower and "mật khẩu" in lower:
        return True
    # CHỈ dùng tín hiệu mạnh — KHÔNG đếm "đăng nhập" / "tạo tài khoản" lẻ (nav/footer mọi trang FB đều có)
    strong_signals = [
        "log in to facebook",
        "explore the things you love",
        "sign up for facebook",
        "forgotten password",
        "forgot password",
        "email address or mobile number",
        "use the facebook app",
        "this browser is not supported",
        "unsupported-interstitial",
        "nhập mật khẩu",
        "quên mật khẩu",
    ]
    hits = sum(1 for s in strong_signals if s in lower)
    if hits >= 2:
        return True
    if hits >= 1 and len(text) < 2200 and (
        "password" in lower or "mật khẩu" in lower or "forgot" in lower
    ):
        return True
    return False


def is_invalid_fb_comment_text(text: str) -> bool:
    """
    Loại bỏ blob SVG/path, chuỗi URL-encode, markup — không phải lời bình luận thật.
    (Hay gặp khi Crawl4AI lấy nhầm icon/ảnh vector trong khối comment.)
    """
    if not text:
        return True
    t = text.strip()
    if len(t) < 2:
        return True
    if len(t) > 14000:
        return True
    low = t.lower()
    hex_esc = len(re.findall(r"%[0-9A-Fa-f]{2}", t))
    if hex_esc > 35:
        return True
    pct = t.count("%")
    if pct > 25 and pct / max(len(t), 1) > 0.06:
        return True
    if any(x in low for x in ("%3cpath", "%3csvg", "<path", "<svg", "xmlns=", "viewbox=")):
        return True
    if "'m" in low and "l" in low and re.search(r"['\"]\s*m[\d.\s,-]{40,}", t):
        return True
    if len(t) > 200 and re.search(r"[Mm]\s*[\d.,\s-]{100,}", t):
        narrow = sum(1 for c in t if c.isascii() and (c.isdigit() or c in ".,- \n\t"))
        if narrow / len(t) > 0.82:
            return True
    letters_vi = sum(
        1
        for c in t
        if c.isalpha() or c in "àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
    )
    if len(t) > 180 and letters_vi / len(t) < 0.06:
        return True
    # Link-heavy spam: many FB comments still have 2 URLs (author profile + media).
    # Only treat as invalid when URL count is high or the text is mostly URLs / clear ad patterns.
    urls = re.findall(r"https?://\S+", t, flags=re.I)
    n_urls = len(urls)
    if n_urls >= 4:
        return True
    if n_urls >= 3:
        url_chars = sum(len(u) for u in urls)
        if url_chars / max(len(t), 1) > 0.45 or len(t) > 320:
            return True
    if n_urls >= 2:
        if re.search(
            r"(s\.shopee\.vn|shopee\.vn|lazada|tiktok\.com|doubleclick|utm_source=|utm_medium=|gclid=)",
            low,
        ):
            return True
        url_chars = sum(len(u) for u in urls)
        if len(t) > 420 or url_chars / max(len(t), 1) > 0.58:
            return True
    if n_urls >= 1:
        # Do NOT match external.*fbcdn — normal image comments use that host.
        if re.search(
            r"(utm_source=|utm_medium=|utm_campaign=|fbclid=|gclid=|l\.facebook\.com|lm\.facebook\.com|s\.shopee\.vn)",
            low,
        ):
            return True
        url_chars = sum(len(u) for u in urls)
        if len(t) > 700 and url_chars / max(len(t), 1) > 0.42:
            return True
    if re.search(r"(https?://\S{120,})", t, flags=re.I):
        return True
    return False


def comment_resembles_post_body(comment: str, post_body: str) -> bool:
    """Tránh lưu toàn bộ (hoặc gần toàn bộ) nội dung bài như một bình luận."""
    if not comment or not post_body:
        return False
    if len(comment.strip()) < 30 or len(post_body.strip()) < 40:
        return False
    a = comment.strip()[:2000]
    b = post_body.strip()[:2000]
    return difflib.SequenceMatcher(None, a, b).ratio() > 0.82


def merge_facebook_comment_lists(*lists: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Gộp nhiều nguồn (Crawl4AI + mbasic) — trùng nội dung + user thì chỉ giữ một."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for lst in lists:
        for c in lst:
            text = (c.get("comment_text") or "").strip()
            user = (c.get("username") or "").strip()
            if len(text) < 2 or is_invalid_fb_comment_text(text):
                continue
            key = (text[:500], user[:100])
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
    return out


def _facebook_href_looks_like_comment_author(href: str) -> bool:
    """URL tên người bình luận — gom nhiều pattern (Demo1 + profile/vanity/group)."""
    h = href.lower()
    if "l.facebook.com" in h or "lm.facebook.com" in h:
        if "comment_id" in h or "fbid" in h or "u=https%3a%2f%2f" in h:
            return True
    markers = (
        "comment_id=",
        "reply_comment_id=",
        "reply_comment_fbid",
        "comment_fbid",
        "comment_tracking=",
        "ft_ent_identifier=",
        "rc.pfbid",
        "&reply=",
        "reply=",
        "/comment/",
        "view=comments",
        "story.php",
        "permalink.php",
    )
    if any(m in h for m in markers):
        return True
    if "posts/pfbid" in h or "/posts/" in h:
        return "comment" in h or "reply" in h or "__cft__" in h
    # Profile / nickname (Crawl4AI hay xuất, trước đây bị bỏ qua → ít bình luận)
    if "profile.php" in h and "id=" in h:
        return True
    if "/people/" in h or "people%2f" in h:
        return True
    if "facebook.com/groups/" in h and "/user/" in h:
        return True
    # Vanity path đơn (không phải menu chung)
    _skip = {
        "share", "groups", "watch", "reel", "reels", "marketplace", "gaming",
        "events", "photo", "stories", "login", "recover", "pages", "messages",
        "notifications", "saved", "policies", "help", "privacy", "legal",
    }
    m = re.match(
        r"^https?://(?:www\.|web\.|m\.)?(?:facebook\.com|fb\.com)/([a-z0-9][a-z0-9._\-]{0,100})/?(?:\?|#|$)",
        href.strip(),
        re.I,
    )
    if m:
        seg = m.group(1).lower()
        if seg not in _skip and "story.php" not in h:
            return True
    return False


def _fb_split_reaction_tail(parts: list[str]) -> tuple[list[str], int]:
    """Bỏ dòng chỉ số react / '1,2k' ở cuối khối bình luận; trả về like ước lượng."""
    if not parts:
        return parts, 0
    out = list(parts)
    best = 0
    while out:
        raw = out[-1].strip().replace("\u00a0", " ")
        low = raw.lower()
        if low in ("haha", "love", "care", "wow", "sad", "angry", "like", "thích"):
            out.pop()
            continue
        plain = raw.replace(",", "").replace(".", "")
        if re.fullmatch(r"\d{1,7}", plain):
            try:
                best = max(best, int(plain))
                out.pop()
                continue
            except ValueError:
                break
        km = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*([km])\s*$", low)
        if km:
            try:
                base = float(km.group(1).replace(",", "."))
                mult = 1000 if km.group(2) == "k" else 1_000_000
                best = max(best, int(base * mult))
            except ValueError:
                pass
            out.pop()
            continue
        if "reaction" in low and re.search(r"\d", raw):
            nums = re.findall(r"\d+", raw)
            if nums:
                best = max(best, int(nums[0]))
            out.pop()
            continue
        break
    return out, best


def crawl_facebook_comments(markdown_data: str, article_url: str, limit: int = 200) -> list[dict[str, Any]]:
    """
    Parse Facebook comments từ markdown Crawl4AI — cùng logic Reputa-Demo1:
    dòng [Tên](https://facebook.com/...) + các dòng nội dung phía dưới (không bắt buộc comment_id= trong URL).
    """
    comments: list[dict[str, Any]] = []
    if not markdown_data:
        return comments

    # Reputa-Demo1: không chặn sớm bằng _is_fb_login_wall_content (nav/footer hay khiến [] cả bài public)

    lines = _clean_fb_emoji(markdown_data).split("\n")
    _fb_author_line = re.compile(
        r"^(?:[*•]\s*)?\[([^\]]+)\]\(\s*(https?://(?:www\.|web\.|m\.|mbasic\.|l\.|lm\.|touch\.)?(?:facebook\.com|fb\.com)[^)]+)\)\s*$",
        re.I,
    )
    _stop_ui = {
        "like", "reply", "share", "follow", "all reactions:",
        "view 1 reply", "view more replies", "most relevant", "all comments",
        "see more", "write a comment", "đăng nhập",
    }

    idx = 0
    while idx < len(lines) and len(comments) < limit:
        line = lines[idx].strip()
        m = _fb_author_line.match(line)
        if m:
            user_name = m.group(1).strip()
            href = m.group(2).strip()
            if len(user_name) < 2 or "đăng nhập" in user_name.lower():
                idx += 1
                continue
            if not _facebook_href_looks_like_comment_author(href):
                idx += 1
                continue

            parts: list[str] = []
            c_idx = idx + 1
            max_scan = idx + 40
            while c_idx < len(lines) and c_idx < max_scan and len(parts) < 22:
                n_line = lines[c_idx].strip()
                if not n_line:
                    if parts:
                        break
                    c_idx += 1
                    continue
                low = n_line.lower()
                if n_line.startswith("![]") or n_line == "Top fan":
                    c_idx += 1
                    continue
                if low in _stop_ui or (low.startswith("view ") and "repl" in low):
                    break
                if _fb_author_line.match(n_line) or _fb_author_line.match(
                    re.sub(r"^[*•]\s*", "", n_line)
                ):
                    break
                mm = re.match(
                    r"^\[.*?\]\(\s*(https?://(?:www\.|web\.|m\.|mbasic\.|l\.|lm\.)?(?:facebook\.com|fb\.com)/[^)]+)\)\s*$",
                    n_line,
                    re.I,
                )
                if mm and _facebook_href_looks_like_comment_author(mm.group(1)):
                    break
                parts.append(n_line)
                c_idx += 1

            parts, likes_guess = _fb_split_reaction_tail(parts)
            comment_text = normalize_unicode(" ".join(parts)).strip()
            if comment_text and len(comment_text) > 1 and comment_text.lower() not in _stop_ui:
                if is_fb_login_placeholder_text(comment_text) or is_invalid_fb_comment_text(comment_text):
                    idx = c_idx
                    continue
                if not any(c["comment_text"] == comment_text for c in comments):
                    sentiment_data = analyze_sentiment(comment_text)
                    comments.append(
                        {
                            "source": "facebook",
                            "article_url": article_url,
                            "comment_text": comment_text,
                            "username": user_name,
                            "like_count": likes_guess,
                            "reply_count": 0,
                            "created_at": None,
                            "sentiment": sentiment_data.get("label", "neutral"),
                            "sentiment_score": sentiment_data.get("score", 0.5),
                        }
                    )
            idx = c_idx
        else:
            idx += 1

    # Fallback: một số nguồn markdown rơi về dạng "* 3 ngày Tên Người ...nội dung..."
    # (không còn cấu trúc [Tên](url)), nên parse thêm để tăng độ phủ bình luận.
    if len(comments) < max(8, min(limit, 40)):
        star_line_re = re.compile(
            r"^\*\s*\d+\s*(?:phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\s+(.+)$",
            re.I,
        )

        def _looks_like_name_word(token: str) -> bool:
            token = token.strip(" .,:;!?-")
            if not token:
                return False
            if len(token) <= 1:
                return False
            return token[0].isupper()

        for raw in lines:
            if len(comments) >= limit:
                break
            line = raw.strip()
            m = star_line_re.match(line)
            if not m:
                continue
            payload = m.group(1).strip()
            if len(payload) < 6:
                continue

            words = payload.split()
            name_parts: list[str] = []
            rest_start = 0
            for i, w in enumerate(words[:7]):
                if _looks_like_name_word(w):
                    name_parts.append(w)
                    rest_start = i + 1
                    continue
                break
            username = " ".join(name_parts).strip()
            comment_text = " ".join(words[rest_start:]).strip() if rest_start < len(words) else payload
            if len(comment_text) < 3:
                continue
            if is_fb_login_placeholder_text(comment_text) or is_invalid_fb_comment_text(comment_text):
                continue
            if any(c["comment_text"] == comment_text for c in comments):
                continue

            sentiment_data = analyze_sentiment(comment_text)
            comments.append(
                {
                    "source": "facebook",
                    "article_url": article_url,
                    "comment_text": comment_text,
                    "username": username or "Ẩn danh",
                    "like_count": 0,
                    "reply_count": 0,
                    "created_at": None,
                    "sentiment": sentiment_data.get("label", "neutral"),
                    "sentiment_score": sentiment_data.get("score", 0.5),
                }
            )
    return comments


def crawl_facebook_comments_from_html(raw_html: str, article_url: str, limit: int = 200) -> list[dict[str, Any]]:
    """
    Extract comments from Facebook raw HTML (mbasic / m.facebook.com).
    Supports multiple HTML structures used by different FB mobile versions.
    """
    if not raw_html:
        return []

    comments: list[dict[str, Any]] = []
    seen: set[str] = set()

    # === mbasic.facebook.com patterns ===
    # Pattern 1: data-sigil="comment-body"
    body_with_user_re = re.compile(
        r'<h3[^>]*>\s*<a[^>]*>([^<]{2,60})</a>\s*</h3>'
        r'.*?'
        r'data-sigil="comment-body"[^>]*>(.*?)</div>',
        re.S | re.I,
    )
    for m in body_with_user_re.finditer(raw_html):
        username = strip_html(m.group(1)).strip()
        text = strip_html(m.group(2)).strip()
        text = normalize_unicode(text)
        if (
            _is_fb_noise(text)
            or is_fb_login_placeholder_text(text)
            or is_invalid_fb_comment_text(text)
            or len(text) < 4
            or text in seen
        ):
            continue
        seen.add(text)
        sentiment_data = analyze_sentiment(text[:512])
        comments.append({
            "source": "facebook",
            "article_url": article_url,
            "comment_text": text,
            "username": username or "Ẩn danh",
            "like_count": 0, "reply_count": 0, "created_at": None,
            "sentiment": sentiment_data.get("label", "neutral"),
            "sentiment_score": sentiment_data.get("score", 0.5),
        })
        if len(comments) >= limit:
            return comments

    # Pattern 2: comment-body without structured user heading
    if not comments:
        body_re = re.compile(r'data-sigil="comment-body"[^>]*>(.*?)</div>', re.S | re.I)
        for m in body_re.finditer(raw_html):
            text = strip_html(m.group(1)).strip()
            text = normalize_unicode(text)
            if (
                _is_fb_noise(text)
                or is_fb_login_placeholder_text(text)
                or is_invalid_fb_comment_text(text)
                or len(text) < 4
                or text in seen
            ):
                continue
            seen.add(text)
            sentiment_data = analyze_sentiment(text[:512])
            comments.append({
                "source": "facebook",
                "article_url": article_url,
                "comment_text": text,
                "username": "Ẩn danh",
                "like_count": 0, "reply_count": 0, "created_at": None,
                "sentiment": sentiment_data.get("label", "neutral"),
                "sentiment_score": sentiment_data.get("score", 0.5),
            })
            if len(comments) >= limit:
                return comments

    # Pattern 3: m.facebook.com — profile link + adjacent text div
    if not comments:
        m_fb_comment_re = re.compile(
            r'<a[^>]*href="/([a-zA-Z0-9._]+)\?'
            r'[^"]*"[^>]*>\s*<span[^>]*>([^<]{2,60})</span>'
            r'.*?'
            r'<span[^>]*>([^<]{4,500})</span>',
            re.S | re.I,
        )
        for m in m_fb_comment_re.finditer(raw_html):
            username = strip_html(m.group(2)).strip()
            text = strip_html(m.group(3)).strip()
            text = normalize_unicode(text)
            if (
                _is_fb_noise(text)
                or is_fb_login_placeholder_text(text)
                or is_invalid_fb_comment_text(text)
                or _is_fb_noise(username)
                or len(text) < 4
                or text in seen
            ):
                continue
            seen.add(text)
            sentiment_data = analyze_sentiment(text[:512])
            comments.append({
                "source": "facebook",
                "article_url": article_url,
                "comment_text": text,
                "username": username or "Ẩn danh",
                "like_count": 0, "reply_count": 0, "created_at": None,
                "sentiment": sentiment_data.get("label", "neutral"),
                "sentiment_score": sentiment_data.get("score", 0.5),
            })
            if len(comments) >= limit:
                return comments

    # Pattern 4: HTML desktop (Crawl4AI raw_html) — khối gần comment_id + span dir="auto"
    if len(comments) < limit:
        desk_re = re.compile(
            r"comment_id=\d+[\s\S]{0,1200}?<span[^>]*\bdir=[\"']auto[\"'][^>]*>([^<]{8,2500})</span>",
            re.I,
        )
        for m in desk_re.finditer(raw_html):
            text = strip_html(m.group(1)).strip()
            text = normalize_unicode(text)
            if (
                _is_fb_noise(text)
                or is_fb_login_placeholder_text(text)
                or is_invalid_fb_comment_text(text)
                or len(text) < 8
                or text in seen
            ):
                continue
            seen.add(text)
            sentiment_data = analyze_sentiment(text[:512])
            comments.append({
                "source": "facebook",
                "article_url": article_url,
                "comment_text": text,
                "username": "Ẩn danh",
                "like_count": 0, "reply_count": 0, "created_at": None,
                "sentiment": sentiment_data.get("label", "neutral"),
                "sentiment_score": sentiment_data.get("score", 0.5),
            })
            if len(comments) >= limit:
                return comments

    # Pattern 5: JSON blobs trong script (Comet) — fallback khi DOM comment không render đầy đủ.
    if len(comments) < limit:
        json_comment_patterns = [
            re.compile(
                r'comment_id\\":\\?"?\d+\\?"?[\s\S]{0,1600}?body\\":\{\\"text\\":\\"([^"\\]{8,2500}(?:\\.[^"\\]*)*)\\"',
                re.I,
            ),
            re.compile(
                r'comment_id\\":\\?"?\d+\\?"?[\s\S]{0,1600}?preferred_body\\":\{\\"text\\":\\"([^"\\]{8,2500}(?:\\.[^"\\]*)*)\\"',
                re.I,
            ),
        ]
        for patt in json_comment_patterns:
            for m in patt.finditer(raw_html):
                text = m.group(1)
                text = text.replace("\\n", " ").replace("\\t", " ").replace("\\/", "/")
                text = re.sub(r"\\u[0-9a-fA-F]{4}", " ", text)
                text = strip_html(text).strip()
                text = normalize_unicode(text)
                text = re.sub(r"\s+", " ", text).strip()
                if (
                    _is_fb_noise(text)
                    or is_fb_login_placeholder_text(text)
                    or is_invalid_fb_comment_text(text)
                    or len(text) < 8
                    or text in seen
                ):
                    continue
                seen.add(text)
                sentiment_data = analyze_sentiment(text[:512])
                comments.append({
                    "source": "facebook",
                    "article_url": article_url,
                    "comment_text": text,
                    "username": "Ẩn danh",
                    "like_count": 0, "reply_count": 0, "created_at": None,
                    "sentiment": sentiment_data.get("label", "neutral"),
                    "sentiment_score": sentiment_data.get("score", 0.5),
                })
                if len(comments) >= limit:
                    return comments

    return comments


def _resolve_fb_storage_state_path() -> str:
    raw = (getattr(settings, "FACEBOOK_STORAGE_STATE", "") or "").strip()
    if not raw:
        raw_cookie = (getattr(settings, "FACEBOOK_COOKIE", "") or "").strip()
        if not raw_cookie:
            return ""
        try:
            expires = int((datetime.now(timezone.utc) + timedelta(days=7)).timestamp())
            cookies: list[dict[str, Any]] = []
            for chunk in raw_cookie.split(";"):
                part = (chunk or "").strip()
                if not part or "=" not in part:
                    continue
                name, value = part.split("=", 1)
                name = name.strip()
                value = value.strip()
                if not name:
                    continue
                cookies.append(
                    {
                        "name": name,
                        "value": value,
                        "domain": ".facebook.com",
                        "path": "/",
                        "expires": expires,
                        "httpOnly": name.lower() in {"xs", "c_user", "fr", "datr", "sb"},
                        "secure": True,
                        "sameSite": "None",
                    }
                )
            if not cookies:
                return ""
            tmp_path = str(Path(tempfile.gettempdir()) / "reputa_fb_storage_state.json")
            payload = {"cookies": cookies, "origins": []}
            Path(tmp_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            return tmp_path
        except Exception:
            return ""
    p = Path(raw).expanduser()
    if p.is_file():
        return str(p.resolve())
    if not p.is_absolute():
        repo_root = Path(__file__).resolve().parents[2]
        cand = (repo_root / p).resolve()
        if cand.is_file():
            return str(cand)
    return ""


def _render_facebook_post_html_with_playwright(article_url: str, timeout: int = 45) -> str:
    """
    Crawl HTML đã render từ Facebook post bằng Playwright (không dùng API chính thức).
    Dùng khi parser thường không lấy được bình luận.
    """
    if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        return ""
    if not getattr(settings, "FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED", False):
        return ""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return ""

    storage_state = _resolve_fb_storage_state_path()
    if not storage_state:
        return ""

    timeout_ms = int(max(15, timeout) * 1000)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=bool(getattr(settings, "FACEBOOK_PLAYWRIGHT_HEADLESS", False)),
                args=["--disable-blink-features=AutomationControlled"],
            )
            ctx_kwargs: dict[str, Any] = {
                "locale": "vi-VN",
                "user_agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
            }
            if storage_state:
                ctx_kwargs["storage_state"] = storage_state
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
            page.goto(article_url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=min(12000, timeout_ms))
            except Exception:
                pass

            # Click/scroll để hiện bình luận đầu tiên.
            js_expand = r"""
(() => {
  const txtRe = /view \d+ more|see more|more comment|previous comment|most relevant|all comments|newest|xem thêm|hiển thị|bình luận trước|phù hợp nhất|tất cả bình luận|mới nhất|xem thêm phản hồi|repl/i;
  const nodes = Array.from(document.querySelectorAll('a, div[role="button"], span[role="button"], button'));
  for (const el of nodes) {
    const t = (el.innerText || el.textContent || '').trim();
    if (!t || t.length < 2 || t.length > 120) continue;
    if (txtRe.test(t)) {
      try { el.click(); } catch (e) {}
    }
  }
  window.scrollBy(0, 1200);
})();
"""
            for _ in range(12):
                try:
                    page.evaluate(js_expand)
                except Exception:
                    pass
                time.sleep(0.8)

            html = page.content()
            context.close()
            browser.close()
            return html or ""
    except Exception:
        return ""


def crawl_facebook_comments_via_playwright(article_url: str, limit: int = 10) -> list[dict[str, Any]]:
    """
    Fallback cuối: render DOM bài viết bằng Playwright rồi parse comment từ HTML.
    """
    html = _render_facebook_post_html_with_playwright(article_url, timeout=45)
    if not html:
        return []
    return crawl_facebook_comments_from_html(html, article_url, limit=max(1, int(limit)))


def extract_comments_from_content(
    text: str,
    article_url: str,
    limit: int = 50,
    is_facebook: bool = False,
) -> list[dict[str, Any]]:
    """
    Generic heuristic: extract comment-like content from any crawled text.
    Skips extraction entirely for Facebook login walls (returns []).
    """
    if not text or len(text) < 50:
        return []

    # Reject Facebook login-wall content
    if is_facebook:
        return []

    comments: list[dict[str, Any]] = []
    seen: set[str] = set()
    lines = text.split('\n')
    idx = 0

    name_re = re.compile(r'^[A-ZÀ-Ỹa-zà-ỹ][A-Za-zÀ-Ỹà-ỹ\s.\-]{2,40}$')
    noise = _FB_NOISE_LINES  # reuse the comprehensive noise set

    while idx < len(lines):
        line = lines[idx].strip()
        idx += 1
        if not line or len(line) < 4:
            continue
        if line.lower() in noise:
            continue
        if any(sub in line.lower() for sub in _FB_NOISE_SUBSTRINGS):
            continue

        if name_re.match(line):
            words = line.split()
            if 1 < len(words) <= 5 and any(w[0].isupper() for w in words if w):
                username = line
                for look in range(idx, min(idx + 4, len(lines))):
                    candidate = lines[look].strip()
                    if not candidate:
                        continue
                    if candidate.lower() in noise or len(candidate) < 5:
                        continue
                    if any(sub in candidate.lower() for sub in _FB_NOISE_SUBSTRINGS):
                        continue
                    if name_re.match(candidate):
                        break
                    norm = normalize_unicode(candidate)
                    if norm and norm not in seen and len(norm) >= 5:
                        seen.add(norm)
                        sentiment_data = analyze_sentiment(norm[:512])
                        comments.append({
                            "source": "web",
                            "article_url": article_url,
                            "comment_text": norm,
                            "username": username,
                            "like_count": 0, "reply_count": 0, "created_at": None,
                            "sentiment": sentiment_data.get("label", "neutral"),
                            "sentiment_score": sentiment_data.get("score", 0.5),
                        })
                        idx = look + 1
                    break
                if len(comments) >= limit:
                    break

    return comments


def build_comment_hash(article_url: str, comment_text: str, created_at: datetime | None) -> str:
    base = f"{article_url}|{comment_text}|{created_at.isoformat() if created_at else ''}"
    return content_hash(base)
