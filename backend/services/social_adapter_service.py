from __future__ import annotations

import re
import hashlib
import html as html_lib
import json
from urllib.parse import urljoin, urlparse
from typing import Any

from backend.utils.ai_service import analyze_sentiment
from backend.utils.text_processing import clean_article_text


_SOCIAL_NOISE = {
    "like",
    "comment",
    "share",
    "follow",
    "reply",
    "view replies",
    "xem thêm",
    "xem thêm bình luận",
    "trả lời",
    "đăng nhập",
    "log in",
    "sign up",
}


def detect_social_platform(url: str) -> str:
    low = (url or "").lower()
    if "reddit.com" in low:
        return "reddit"
    if "tiktok.com" in low:
        return "tiktok"
    if "instagram.com" in low:
        return "instagram"
    if "youtube.com" in low or "youtu.be" in low:
        return "youtube"
    return "unknown"


def extract_social_content_preview(markdown: str, max_chars: int = 6000) -> str:
    text = clean_article_text(markdown or "", strip_social_noise=True, preserve_paragraphs=False) or ""
    if not text:
        text = re.sub(r"\s+", " ", (markdown or "")).strip()
    return text[: max(200, int(max_chars or 6000))]


def _clean_embedded_url(url: str) -> str:
    value = html_lib.unescape(url or "")
    return (
        value.replace("\\/", "/")
        .replace("\\u002F", "/")
        .replace("\\u0026", "&")
        .replace("&amp;", "&")
        .strip()
        .rstrip(").,;\"'")
    )


def _decode_blob(text: str) -> str:
    value = html_lib.unescape(text or "")
    return (
        value.replace("\\/", "/")
        .replace("\\u002F", "/")
        .replace("\\u003D", "=")
        .replace("\\u0026", "&")
        .replace("\\u0025", "%")
    )


_JUNK_MEDIA_HINTS = (
    "rsrc.php",
    "/emoji/",
    "sprite",
    "googletagmanager",
    "facebook.com/tr?",
    "/pixel",
    "analytics.js",
)


def is_junk_social_media_url(url: str) -> bool:
    """Loại avatar UI, sprite, pixel — không dùng làm gallery chính."""
    u = (url or "").strip().lower()
    if not u.startswith("http"):
        return True
    if any(h in u for h in _JUNK_MEDIA_HINTS):
        return True
    if "1x1" in u:
        return True
    return False


def finalize_social_post_dict(post: dict[str, Any]) -> None:
    """Chuẩn hoá media_items + image_urls; gắn link bài TikTok/IG."""
    platform = (post.get("platform") or "").lower()
    pu = (post.get("post_url") or "").strip()
    raw_urls = [
        u
        for u in (post.get("image_urls") or [])
        if isinstance(u, str) and u.startswith("http") and not is_junk_social_media_url(u)
    ]
    seen_norm: set[str] = set()
    cleaned_urls: list[str] = []
    for u in raw_urls:
        norm = u.split("?", 1)[0].strip().lower().rstrip("/")
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        cleaned_urls.append(u.strip())

    img_items: list[dict[str, Any]] = []
    for i, u in enumerate(cleaned_urls[:12]):
        role = "thumbnail" if platform == "tiktok" else "image"
        img_items.append({"type": role, "url": u, "order": i, "low_confidence": False})

    extras: list[dict[str, Any]] = []
    lowp = pu.lower()
    if platform == "tiktok" and "/video/" in lowp:
        extras.append({"type": "video", "url": pu, "order": 900, "low_confidence": False})
    elif platform == "instagram" and pu and any(x in lowp for x in ("/p/", "/reel/", "/tv/")):
        extras.append({"type": "permalink", "url": pu, "order": 901, "low_confidence": False})
    elif platform == "facebook" and pu and "facebook.com" in lowp:
        extras.append({"type": "permalink", "url": pu, "order": 901, "low_confidence": False})

    post["media_items"] = img_items + extras
    post["image_urls"] = [x["url"] for x in img_items][:10]
    if not post["image_urls"] and platform == "tiktok" and extras:
        post["image_urls"] = [extras[0]["url"]]


def _unescape_json_string(value: str) -> str:
    if not value:
        return ""
    try:
        return json.loads(f'"{value}"')
    except Exception:
        return _decode_blob(value)


def _extract_markdown_images(markdown: str, raw_html: str = "", limit: int = 6) -> list[str]:
    candidates: list[str] = []
    for text in (markdown or "", raw_html or ""):
        for pat in (
            r"!\[[^\]]*\]\((https?://[^)]+)\)",
            r'(?:src|poster)=["\'](https?://[^"\']+)["\']',
            r'"thumbnailUrl"\s*:\s*"([^"]+)"',
            r'"display_url"\s*:\s*"([^"]+)"',
        ):
            candidates.extend(_clean_embedded_url(m.group(1)) for m in re.finditer(pat, text, re.I))
    out: list[str] = []
    seen: set[str] = set()
    for u in candidates:
        low = u.lower()
        if not u.startswith("http") or is_junk_social_media_url(u):
            continue
        if not any(x in low for x in ("jpg", "jpeg", "png", "webp", "fbcdn", "cdninstagram", "tiktokcdn", "twimg")):
            continue
        key = u.split("?")[0]
        if key in seen:
            continue
        seen.add(key)
        out.append(u)
        if len(out) >= limit:
            break
    return out


def _parse_count(raw: str) -> int | None:
    if not raw:
        return None
    s = raw.strip().lower().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kmb])?", s)
    if not m:
        return None
    val = float(m.group(1))
    mult = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(m.group(2) or "", 1)
    return int(val * mult)


def _extract_metric(text: str, names: tuple[str, ...]) -> int | None:
    lower = text or ""
    for name in names:
        for pat in (
            rf'"{name}"\s*:\s*(\d+)',
            rf'"{name}"\s*:\s*"([^"]+)"',
            rf'(\d+(?:[\.,]\d+)?\s*[kmb]?)\s*(?:{name})',
        ):
            m = re.search(pat, lower, re.I)
            if m:
                parsed = _parse_count(m.group(1))
                if parsed is not None:
                    return parsed
    return None


def _extract_nearby_metric(text: str, center: int, names: tuple[str, ...], window: int = 5000) -> int | None:
    if center < 0:
        return _extract_metric(text, names)
    chunk = text[max(0, center - window): center + window]
    return _extract_metric(chunk, names)


def _post_id_from_url(platform: str, url: str) -> str:
    parsed = urlparse(url)
    path = (parsed.path or "").strip("/")
    if platform == "instagram":
        m = re.search(r"(?:p|reel|tv)/([^/?#]+)", path, re.I)
        if m:
            return f"ig_{m.group(1)}"
    if platform == "tiktok":
        m = re.search(r"/video/(\d+)", "/" + path, re.I)
        if m:
            return f"tt_{m.group(1)}"
    return f"{platform}_{hashlib.sha256((url or '').encode('utf-8')).hexdigest()[:24]}"


def _context_snippet(markdown: str, url: str, max_chars: int = 900) -> str:
    if not markdown:
        return ""
    idx = markdown.find(url)
    if idx < 0:
        cleaned = extract_social_content_preview(markdown, max_chars=max_chars)
        return cleaned[:max_chars]
    start = max(0, idx - 600)
    end = min(len(markdown), idx + len(url) + 900)
    return extract_social_content_preview(markdown[start:end], max_chars=max_chars)


def _is_direct_social_post_url(platform: str, url: str) -> bool:
    low = (url or "").lower()
    if platform == "instagram":
        return bool(re.search(r"instagram\.com/(?:p|reel|tv)/[a-z0-9_-]+", low, re.I))
    if platform == "tiktok":
        return bool(re.search(r"tiktok\.com/@[^/]+/video/\d+", low, re.I))
    return False


def _extract_instagram_json_posts(blob: str, source_url: str, limit: int) -> list[dict[str, Any]]:
    decoded = _decode_blob(blob)
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'"shortcode"\s*:\s*"([A-Za-z0-9_-]{5,})"', decoded):
        shortcode = m.group(1)
        if shortcode in seen:
            continue
        seen.add(shortcode)
        center = m.start()
        chunk = decoded[max(0, center - 9000): center + 14000]
        caption = ""
        for pat in (
            r'"edge_media_to_caption"\s*:\s*\{\s*"edges"\s*:\s*\[\s*\{\s*"node"\s*:\s*\{\s*"text"\s*:\s*"((?:\\"|[^"])*)"',
            r'"caption"\s*:\s*\{\s*"text"\s*:\s*"((?:\\"|[^"])*)"',
            r'"accessibility_caption"\s*:\s*"((?:\\"|[^"])*)"',
        ):
            cm = re.search(pat, chunk, re.I)
            if cm:
                caption = _unescape_json_string(cm.group(1)).strip()
                break
        gallery: list[str] = []
        for dm in re.finditer(r'"display_url"\s*:\s*"([^"]+)"', chunk, re.I):
            du = _clean_embedded_url(dm.group(1))
            if du and not is_junk_social_media_url(du):
                bn = du.split("?", 1)[0].lower().rstrip("/")
                if bn not in {g.split("?", 1)[0].lower().rstrip("/") for g in gallery}:
                    gallery.append(du)
            if len(gallery) >= 12:
                break
        if not gallery:
            dm = re.search(r'"thumbnail_src"\s*:\s*"([^"]+)"', chunk, re.I)
            if dm:
                one = _clean_embedded_url(dm.group(1))
                if one and not is_junk_social_media_url(one):
                    gallery = [one]
        url = f"https://www.instagram.com/p/{shortcode}/"
        if "/reel/" in source_url.lower():
            url = f"https://www.instagram.com/reel/{shortcode}/"
        media = gallery if gallery else _extract_markdown_images(chunk, "", limit=6)
        if not caption and not media:
            continue
        comments: list[dict[str, Any]] = []
        for cm in re.finditer(
            r'"text"\s*:\s*"((?:\\"|[^"])*)".{0,900}?"username"\s*:\s*"([^"]+)"',
            chunk,
            re.I | re.S,
        ):
            text = _unescape_json_string(cm.group(1)).strip()
            user = _unescape_json_string(cm.group(2)).strip("@")
            if len(text) < 3 or text == caption:
                continue
            sen = analyze_sentiment(text[:512])
            comments.append({
                "source": "instagram",
                "article_url": "",
                "comment_text": text[:2000],
                "username": user,
                "like_count": 0,
                "reply_count": 0,
                "created_at": None,
                "sentiment": sen.get("label", "neutral"),
                "sentiment_score": sen.get("score", 0.5),
            })
            if len(comments) >= 30:
                break
        out.append({
            "platform": "instagram",
            "post_url": url,
            "post_id": f"ig_{shortcode}",
            "content_text": caption[:5000],
            "author_name": "",
            "image_urls": media,
            "like_count": _extract_nearby_metric(decoded, center, ("edge_media_preview_like", "like_count", "likeCount", "count")),
            "comment_count": _extract_nearby_metric(decoded, center, ("edge_media_to_comment", "comment_count", "commentCount")),
            "share_count": None,
            "view_count": _extract_nearby_metric(decoded, center, ("video_view_count", "view_count", "play_count")),
            "comments": comments,
        })
        if len(out) >= limit:
            break
    return out


def _extract_tiktok_json_posts(blob: str, source_url: str, limit: int) -> list[dict[str, Any]]:
    decoded = _decode_blob(blob)
    username = ""
    m_user = re.search(r"tiktok\.com/@([^/\s\"')]+)", source_url, re.I)
    if m_user:
        username = m_user.group(1)
    seen: set[str] = set()
    out: list[dict[str, Any]] = []

    def _append_tt_video(video_id: str, center: int, chunk: str, *, from_canonical_url: bool) -> None:
        nonlocal out
        if video_id in seen:
            return
        author = username
        am = re.search(r'"uniqueId"\s*:\s*"([^"]+)"', chunk, re.I) or re.search(r'"nickname"\s*:\s*"([^"]+)"', chunk, re.I)
        if am and not author:
            author = _unescape_json_string(am.group(1)).strip("@")
        desc = ""
        dm = re.search(r'"desc"\s*:\s*"((?:\\"|[^"])*)"', chunk, re.I) or re.search(r'"description"\s*:\s*"((?:\\"|[^"])*)"', chunk, re.I)
        if dm:
            desc = _unescape_json_string(dm.group(1)).strip()
        cover = ""
        for pat in (
            r'"cover"\s*:\s*"([^"]+)"',
            r'"dynamicCover"\s*:\s*"([^"]+)"',
            r'"originCover"\s*:\s*"([^"]+)"',
            r'"videoCover"\s*:\s*"([^"]+)"',
        ):
            cm = re.search(pat, chunk, re.I)
            if cm:
                cover = _clean_embedded_url(cm.group(1))
                break
        if not author:
            author = username or "tiktok"
        video_url = f"https://www.tiktok.com/@{author}/video/{video_id}" if author else f"https://www.tiktok.com/video/{video_id}"
        media = [cover] if cover else _extract_markdown_images(chunk, "", limit=3)
        if not from_canonical_url:
            if "/video/" not in chunk and '"desc"' not in chunk and '"stats"' not in chunk and '"video"' not in chunk:
                return
            if not desc and not media:
                return
        seen.add(video_id)
        out.append({
            "platform": "tiktok",
            "post_url": video_url,
            "post_id": f"tt_{video_id}",
            "content_text": desc[:5000],
            "author_name": f"@{author}" if author else "",
            "image_urls": media,
            "like_count": _extract_nearby_metric(decoded, center, ("diggCount", "likeCount", "likes")),
            "comment_count": _extract_nearby_metric(decoded, center, ("commentCount", "comments")),
            "share_count": _extract_nearby_metric(decoded, center, ("shareCount", "shares")),
            "view_count": _extract_nearby_metric(decoded, center, ("playCount", "viewCount", "views")),
            "comments": [],
        })

    # Canonical /@handle/video/<id> in SSR — ít false positive hơn so với id số generic.
    for m in re.finditer(r'https?://(?:www\.)?tiktok\.com/@[^/\s\"\'<>]+/video/(\d{8,})', decoded, re.I):
        vid = m.group(1)
        if vid in seen:
            continue
        c0 = m.start()
        chunk0 = decoded[max(0, c0 - 12000): c0 + 18000]
        _append_tt_video(vid, c0, chunk0, from_canonical_url=True)
        if len(out) >= limit:
            return out

    for m in re.finditer(r'"id"\s*:\s*"(\d{8,})"', decoded):
        video_id = m.group(1)
        if video_id in seen:
            continue
        center = m.start()
        chunk = decoded[max(0, center - 10000): center + 18000]
        _append_tt_video(video_id, center, chunk, from_canonical_url=False)
        if len(out) >= limit:
            break
    return out


def extract_social_posts_from_crawl(
    platform: str,
    source_url: str,
    markdown: str,
    raw_html: str = "",
    limit: int = 50,
    debug: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Best-effort multi-post extractor for public Instagram/TikTok profiles or direct posts."""
    platform = (platform or "").lower()
    source_url = source_url or ""
    blob = _decode_blob("\n".join([markdown or "", raw_html or ""]))
    debug = debug if isinstance(debug, dict) else None
    patterns: list[str] = []
    if platform == "instagram":
        patterns = [
            r"https?://(?:www\.)?instagram\.com/(?:p|reel|tv)/[A-Za-z0-9_-]+/?",
            r'/(?:p|reel|tv)/[A-Za-z0-9_-]+/?',
        ]
    elif platform == "tiktok":
        patterns = [
            r"https?://(?:www\.)?tiktok\.com/@[^/\s)\"']+/video/\d+",
            r"/@[^/\s)\"']+/video/\d+",
        ]
    else:
        return []

    seen: set[str] = set()
    posts: list[dict[str, Any]] = []
    json_posts = (
        _extract_instagram_json_posts(blob, source_url, max(1, min(50, int(limit or 50))))
        if platform == "instagram"
        else _extract_tiktok_json_posts(blob, source_url, max(1, min(50, int(limit or 50))))
    )
    for item in json_posts:
        seen.add(item["post_url"])
        posts.append(item)
    if debug is not None:
        debug["json_posts"] = len(json_posts)
        debug["anchor_candidates"] = 0
        debug["skipped_profile_metadata"] = False
    for pat in patterns:
        for m in re.finditer(pat, blob, re.I):
            if debug is not None:
                debug["anchor_candidates"] = int(debug.get("anchor_candidates") or 0) + 1
            raw = _clean_embedded_url(m.group(0))
            url = raw if raw.startswith("http") else urljoin(source_url, raw)
            parsed = urlparse(url)
            canonical = parsed._replace(query="", fragment="").geturl().rstrip("/")
            if canonical in seen:
                continue
            seen.add(canonical)
            snippet = _context_snippet(markdown or blob, raw)
            media = _extract_markdown_images(snippet, raw_html, limit=4)
            if not snippet and not media:
                continue
            post = {
                "platform": platform,
                "post_url": canonical,
                "post_id": _post_id_from_url(platform, canonical),
                "content_text": snippet[:5000] if snippet else "",
                "author_name": "",
                "image_urls": media,
                "like_count": _extract_nearby_metric(blob, m.start(), ("likeCount", "likes", "diggCount", "lượt thích", "likes_count")),
                "comment_count": _extract_nearby_metric(blob, m.start(), ("commentCount", "comments", "edge_media_to_comment", "lượt bình luận")),
                "share_count": _extract_nearby_metric(blob, m.start(), ("shareCount", "shares", "share_count", "lượt chia sẻ")),
                "view_count": _extract_nearby_metric(blob, m.start(), ("playCount", "viewCount", "views", "lượt xem")),
                "comments": extract_social_comments_from_markdown(snippet, source=platform, limit=30),
            }
            # JSON extraction usually has better caption/metrics. Prefer it when same external id already exists.
            if post["post_id"] not in {p.get("post_id") for p in posts}:
                posts.append(post)
            if len(posts) >= max(1, min(50, int(limit or 50))):
                lim = max(1, min(50, int(limit or 50)))
                for p in posts:
                    finalize_social_post_dict(p)
                return posts[:lim]
    if not posts and _is_direct_social_post_url(platform, source_url):
        content = extract_social_content_preview(markdown or raw_html, max_chars=3000)
        media = _extract_markdown_images(markdown, raw_html, limit=6)
        if content or media:
            posts.append({
                "platform": platform,
                "post_url": source_url.rstrip("/"),
                "post_id": _post_id_from_url(platform, source_url),
                "content_text": content[:5000],
                "author_name": "",
                "image_urls": media,
                "like_count": _extract_metric(blob, ("likeCount", "likes", "diggCount", "lượt thích")),
                "share_count": _extract_metric(blob, ("shareCount", "shares", "lượt chia sẻ")),
                "view_count": _extract_metric(blob, ("playCount", "viewCount", "views", "lượt xem")),
                "comments": extract_social_comments_from_markdown(markdown or raw_html, source=platform, limit=20),
            })
    elif not posts and debug is not None:
        debug["skipped_profile_metadata"] = True
    lim = max(1, min(50, int(limit or 50)))
    for p in posts:
        finalize_social_post_dict(p)
    return posts[:lim]


def _looks_like_comment_line(line: str) -> tuple[bool, str, str]:
    raw = (line or "").strip()
    if len(raw) < 5:
        return False, "", ""
    low = raw.lower()
    if low in _SOCIAL_NOISE:
        return False, "", ""
    if re.search(r"https?://", raw):
        return False, "", ""

    # Dạng "username: nội dung"
    m = re.match(r"^([@\w.\-]{2,32})\s*:\s*(.+)$", raw)
    if m:
        user = m.group(1).strip("@")
        body = m.group(2).strip()
        if len(body) >= 4:
            return True, user, body

    # Dạng markdown "* **username** comment..."
    m = re.match(r"^[\-\*\u2022]?\s*\*{0,2}([@\w.\-]{2,32})\*{0,2}\s+(.+)$", raw)
    if m:
        user = m.group(1).strip("@")
        body = m.group(2).strip()
        if len(body) >= 8:
            return True, user, body

    # Fallback: câu ngắn vừa phải, không phải tiêu đề.
    if 8 <= len(raw) <= 240 and not raw.startswith("#"):
        return True, "", raw
    return False, "", ""


def extract_social_comments_from_markdown(
    markdown: str,
    source: str,
    limit: int = 50,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    target = max(1, int(limit or 50))

    for line in (markdown or "").splitlines():
        ok, username, text = _looks_like_comment_line(line)
        if not ok:
            continue
        key = (username.lower(), text.lower())
        if key in seen:
            continue
        seen.add(key)
        sen = analyze_sentiment(text[:512])
        out.append(
            {
                "source": source,
                "article_url": "",
                "comment_text": text[:2000],
                "username": username,
                "like_count": 0,
                "reply_count": 0,
                "created_at": None,
                "sentiment": sen.get("label", "neutral"),
                "sentiment_score": sen.get("score", 0.5),
            }
        )
        if len(out) >= target:
            break
    return out


def _extract_og_description(page_html: str) -> str:
    """Parse og:description; never raises — OG miss = empty string."""
    if not page_html:
        return ""
    try:
        chunk = page_html[:800_000]
        for pat in (
            r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
        ):
            m = re.search(pat, chunk, re.I)
            if m:
                t = html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
                t = re.sub(r"\s+", " ", t)
                if len(t) >= 20:
                    return t[:5000]
    except Exception:
        return ""
    return ""


def _extract_og_title(page_html: str) -> str:
    if not page_html:
        return ""
    try:
        chunk = page_html[:400_000]
        for pat in (
            r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
        ):
            m = re.search(pat, chunk, re.I)
            if m:
                t = html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
                if len(t) >= 3 and "instagram" not in t.lower()[:40]:
                    return t[:500]
    except Exception:
        return ""
    return ""


def _url_match_score(post_url: str, source_url: str) -> int:
    """Higher = better match."""
    if not post_url or not source_url:
        return 0
    a = post_url.split("?")[0].rstrip("/").lower()
    b = source_url.split("?")[0].rstrip("/").lower()
    if a == b:
        return 100
    if a in b or b in a:
        return 80
    try:
        pa = urlparse(a)
        pb = urlparse(b)
        if pa.path and pb.path and pa.path == pb.path:
            return 70
        if pa.path and pa.path in pb.path:
            return 50
    except Exception:
        pass
    return 0


def select_social_post_for_url(posts: list[dict[str, Any]], source_url: str) -> dict[str, Any] | None:
    if not posts:
        return None
    ranked: list[tuple[int, int, dict[str, Any]]] = []
    for p in posts:
        sc = _url_match_score(p.get("post_url") or "", source_url)
        lc = len((p.get("content_text") or "").strip())
        ranked.append((sc, lc, p))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return ranked[0][2]


def merge_url_social_comments(primary: list[dict[str, Any]], secondary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dedupe by (username, text prefix)."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for lst in (primary, secondary):
        for c in lst or []:
            text = (c.get("comment_text") or "").strip().lower()
            user = (c.get("username") or "").strip().lower()
            key = (user, text[:240])
            if len(text) < 2 or key in seen:
                continue
            seen.add(key)
            out.append(c)
    return out


def refine_social_main_text(platform: str, raw: str) -> str:
    """Remove repeated login/footer noise from crawled social text."""
    if not raw:
        return ""
    skip_sub = (
        "privacy policy", "cookie", "© ", "©", "meta ai", "about jobs",
        "help center", "community guidelines",
    )
    lines_out: list[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if len(s) < 2:
            continue
        low = s.lower()
        if any(x in low for x in skip_sub):
            continue
        if low in _SOCIAL_NOISE:
            continue
        lines_out.append(s)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out))
    return text.strip()


def normalize_url_social_bundle(
    platform: str,
    source_url: str,
    markdown: str,
    raw_html: str,
    *,
    max_chars: int = 6000,
    comment_limit: int = 180,
) -> dict[str, Any]:
    """
    Chuẩn hoá Instagram/TikTok: ưu tiên caption từ JSON nhúng trong HTML,
    bổ sung og:description, merge bình luận JSON + markdown.
    """
    platform = (platform or "").lower()
    debug: dict[str, Any] = {}
    posts = extract_social_posts_from_crawl(
        platform, source_url, markdown, raw_html, limit=18, debug=debug
    )
    best = select_social_post_for_url(posts, source_url) if posts else None

    main = ""
    author = ""
    metrics: dict[str, Any] = {"likes": None, "comments": None, "shares": None, "views": None, "saves": None}
    json_comments: list[dict[str, Any]] = []
    image_urls: list[str] = []

    if best:
        main = (best.get("content_text") or "").strip()
        author = (best.get("author_name") or "").strip()
        image_urls = [u for u in (best.get("image_urls") or []) if isinstance(u, str) and u.startswith("http")]
        metrics.update({
            "likes": best.get("like_count"),
            "comments": best.get("comment_count"),
            "shares": best.get("share_count"),
            "views": best.get("view_count"),
            "saves": None,
        })
        json_comments = list(best.get("comments") or [])

    og_desc = _extract_og_description(raw_html or "")
    og_title = _extract_og_title(raw_html or "")

    if len(main) < 40 and og_desc:
        main = og_desc.strip()

    md_comments = extract_social_comments_from_markdown(
        markdown or "", platform, limit=comment_limit
    )
    html_comments = extract_social_comments_from_markdown(
        raw_html or "", platform, limit=comment_limit
    )
    merged_comments = merge_url_social_comments(
        merge_url_social_comments(json_comments, md_comments),
        html_comments,
    )[:comment_limit]

    if len(main) < 40:
        fallback = extract_social_content_preview(markdown or raw_html, max_chars=max_chars)
        main = refine_social_main_text(platform, fallback)

    main = refine_social_main_text(platform, main)[:max_chars]

    title_hint = og_title or author or ""
    if author and og_title and author.lower() not in og_title.lower():
        title_hint = f"{author} — {og_title}".strip(" —")

    return {
        "main_text": main,
        "title_hint": title_hint[:500],
        "author_display": author,
        "metrics": metrics,
        "comments": merged_comments,
        "image_urls": image_urls[:12],
        "json_post_matched": bool(best),
        "og_used_for_body": bool(best is None or len((best.get("content_text") or "").strip()) < 40) and bool(og_desc),
        "debug": debug,
    }
