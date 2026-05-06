"""
Chuẩn hóa URL Facebook để crawl.

mbasic.facebook.com với trình duyệt tự động thường chỉ nhận trang đăng nhập — không có nội dung/bình luận.
Mặc định dùng www.facebook.com (desktop). Bật mbasic: FACEBOOK_CRAWL_USE_MBASIC=true.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse, urlunparse


def normalize_facebook_crawl_url(url: str) -> tuple[str, bool]:
    """
    Trả về (url_fetch, is_facebook).
    """
    raw = (url or "").strip()
    if not raw:
        return raw, False
    low = raw.lower()
    if "facebook.com" not in low and "fb.com" not in low:
        return raw, False

    p = urlparse(raw)
    scheme = p.scheme or "https"
    host = (p.netloc or "").lower()

    if "fb.watch" in host:
        return raw, True

    if host.startswith("l.facebook.com") or host.startswith("lm.facebook.com"):
        return raw, True

    if host.startswith("mbasic.") or "static.xx.fbcdn" in host or "scontent" in host:
        return raw, True

    if os.getenv("FACEBOOK_CRAWL_USE_MBASIC", "").lower() in ("1", "true", "yes"):
        normalized = urlunparse((scheme, "mbasic.facebook.com", p.path or "", "", p.query or "", ""))
        return normalized, True

    path = p.path or ""
    query = p.query or ""

    if host in ("facebook.com", "fb.com"):
        return urlunparse((scheme, "www.facebook.com", path, "", query, "")), True
    if host.startswith("m.facebook.com"):
        return urlunparse((scheme, "www.facebook.com", path, "", query, "")), True

    return raw, True
