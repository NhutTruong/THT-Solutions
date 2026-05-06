"""
Extract post-relevant images/videos for URL Analyzer.

News/web (reading_order): ưu tiên ảnh trong markdown + vùng thân bài HTML;
tránh quét toàn trang (logo, QC, og/icons lạ). Các nền tảng khác: meta → DOM/markdown.
"""
from __future__ import annotations

import re
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urlparse

_IMAGE_EXT_RE = re.compile(r"\.(jpe?g|png|webp|gif)(\?|#|$)", re.I)
_VIDEO_EXT_RE = re.compile(r"\.(mp4|webm|m3u8)(\?|#|$)", re.I)

_NOISE_SUBSTR = (
    "data:",
    "/rsrc.php",
    "safe_image.php",
    "emoji.php",
    "/emoji/",
    "pixel",
    "tracking",
    "favicon",
    "sprite",
    "profile_pic",
    "/profile",
    "static.xx.fbcdn.net/images/",
    "stickers",
    "whatsapp.com",
    "google-analytics",
    "doubleclick",
)

_FB_BAD_PATH = (
    "/images/emoji/",
    "/images/icons/",
    "/v/t39.3025-1/",
)

_DIM_TINY_RE = re.compile(r"[_\s/(](\d{2,3})x(\d{2,3})[_\s)/.-]", re.I)

# Ảnh menu / quảng cáo / icon — không phải ảnh minh hoạ thân bài
_NEWS_ARTICLE_JUNK_IN_URL = (
    "logo",
    "logow",
    "logo_",
    "/logo",
    "icon-",
    "/icons/",
    "favicon",
    "avatar",
    "admicro",
    "quang-cao",
    "quangcao",
    "advertisement",
    "/ads/",
    "banner-top",
    "banner_",
    "sprite",
    "pixel",
    "spacer",
    "blank.gif",
    "1x1",
    "tracking",
    "emoji",
    "rating-star",
    "google-news",
    "googlenews",
)

_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)", re.I)

# Alt/caption từ UI trang tin (không phải ảnh minh hoạ)
_UI_MEDIA_PHRASES = (
    "thông tin tài khoản",
    "nghe đọc",
    "đọc bài",
    "đăng nhập",
    "đăng ký",
    "tài khoản",
    "listen to",
    "audio",
    "placeholder",
    "avatar",
    "profile",
)

_JUNK_URL_FRAGMENTS_EXTRA = (
    ".svg",
    "silhouette",
    "placeholder",
    "default-avatar",
    "avatar-default",
    "icon-user",
    "no-image",
    "no_image",
    "/sprites/",
    "transparent.gif",
    "spacer.gif",
)

_JUNK_ANCESTOR_CLASS_SUBSTR = (
    "audio-player",
    "player-audio",
    "tts",
    "text-to-speech",
    "box-login",
    "login-box",
    "user-login",
    "account-info",
    "toolbar-social",
    "sticky-bar",
    "tool-bar",
    "widget-account",
    "header-account",
    "tool-detail",
    "toolbar-detail",
    "top-detail",
    "article-meta",
    "author-post",
    "box-author",
    "detail-author",
    "author-name",
    "box-audio",
    "item-listen",
    "listen-audio",
    "social-share",
    "box-share",
    "related-news",
    "tin-lien-quan",
    # Tin liên quan / gợn ý đọc thêm / widget admicro (không phải thân bài)
    "tin-lienquan",
    "tin-khac",
    "tin-khác",
    "box-relative",
    "box-relative-news",
    "relative-news",
    "relative-post",
    "news-relative",
    "related-post",
    "related-story",
    "related_article",
    "related-article",
    "inner-related",
    "article-related",
    "detail-related",
    "detail-relate",
    "news-other",
    "other-news",
    "more-news",
    "promo-news",
    "promo-article",
    "promo-box",
    "reco-news",
    "recommendation",
    "recommend-box",
    "sidebar-news",
    "sidebar-post",
    "sidebar_1",
    "sidebar_2",
    "box-gold",
    "gia-vang",
    "gia_vang",
    "gold-price",
    "banner-app",
    "download-app",
    "app-download",
    "float-news",
    "sticky-news",
    "plugin-news",
    "adm-plugin",
    "box-readmore",
    "read-more-box",
    "doc-ngay",
    "docngay",
    "read-now",
    "doc_now",
    "box-most-read",
    "most-read",
    "zone-news-hot",
    "news-hot",
    "quan-tam",
    "quan_tam",
    "xem-them",
    "chuyen-muc",
    "same-topic",
    "block-tag",
)


_JUNK_ID_SUBSTR = (
    "box_tinlq",
    "tinlq",
    "tin-lien-quan",
    "tinlienquan",
    "tin_lien_quan",
    "tin-khac",
    "tinkhac",
    "related-news",
    "related_news",
    "relatednews",
    "sidebar-news",
    "sidebar_news",
    "promo-article",
    "doc-ngay",
    "docngay",
    "readmore-box",
    "read_more",
    "box-readmore",
)


def _tag_in_junk_zone(tag) -> bool:
    """Đoạn/ảnh nằm trong toolbar, meta tác giả, nghe đọc, sidebar — không tính là thân bài."""
    cur = tag
    depth = 0
    while cur is not None and depth < 22:
        cid = " ".join(
            [
                str(cur.get("id") or ""),
                " ".join(cur.get("class") or []),
                str(cur.get("role") or ""),
                str(cur.get("data-component") or ""),
            ]
        ).lower()
        if any(s in cid for s in _JUNK_ANCESTOR_CLASS_SUBSTR):
            return True
        el_id = (cur.get("id") or "").lower()
        if el_id and any(s in el_id for s in _JUNK_ID_SUBSTR):
            return True
        nm = (cur.name or "").lower()
        if nm in {"nav", "header", "footer", "aside"}:
            return True
        cur = cur.parent
        depth += 1
    return False


def _img_has_junk_ancestor(tag) -> bool:
    """Bỏ ảnh trong khối đọc bài / đăng nhập / toolbar."""
    return _tag_in_junk_zone(tag)


def _text_is_ui_noise(text: str | None) -> bool:
    if not text:
        return False
    t = re.sub(r"\s+", " ", text.strip().lower())
    if len(t) < 4:
        return True
    return any(p in t for p in _UI_MEDIA_PHRASES)


def _normalize_url(u: str) -> str:
    u = (u or "").strip().replace("\\/", "/").replace("&amp;", "&").strip("'\"()[]<>")
    if u.startswith("//"):
        u = "https:" + u
    return u


def _best_img_src_from_tag(tag) -> str | None:
    """Lấy URL ảnh từ img/source: lazy attr, srcset (ưu tiên bản lớn), picture/source."""
    if tag is None:
        return None

    def _ok(u: str) -> bool:
        s = (u or "").strip()
        if not s or s.lower().startswith("data:"):
            return False
        low = s.lower()
        if any(x in low for x in ("transparent.gif", "spacer.gif", "blank.gif", "1x1.gif", "pixel.gif")):
            return False
        return True

    for attr in ("src", "data-src", "data-original", "data-lazy-src"):
        raw = tag.get(attr)
        if raw and _ok(str(raw)):
            return str(raw).strip()

    def _parse_srcset(ss: str) -> str | None:
        if not (ss or "").strip():
            return None
        best_url = None
        best_w = -1
        for part in ss.split(","):
            part = part.strip()
            if not part:
                continue
            bits = part.split()
            url = bits[0].strip()
            if not _ok(url):
                continue
            w = 0
            if len(bits) > 1:
                m = re.match(r"(\d+)w$", bits[-1].strip(), re.I)
                if m:
                    try:
                        w = int(m.group(1))
                    except ValueError:
                        w = 0
            if w >= best_w:
                best_w = w
                best_url = url
        return best_url

    ss = tag.get("srcset")
    u = _parse_srcset(ss or "")
    if u:
        return u

    pic = getattr(tag, "name", None) == "img" and tag.find_parent("picture")
    if pic:
        for src_el in pic.find_all("source"):
            u2 = _parse_srcset((src_el.get("srcset") or "").strip())
            if u2:
                return u2
        for src_el in pic.find_all("source"):
            v = src_el.get("src")
            if v and _ok(str(v)):
                return str(v).strip()
    return None


def _dedupe_key(u: str) -> str:
    try:
        p = urlparse(u)
        path = (p.path or "").rsplit("/", 1)[-1][:80]
        return f"{p.netloc.lower()}/{path}"
    except Exception:
        return u.split("?")[0][:120]


def _should_drop_url(u: str, platform: str) -> bool:
    low = u.lower()
    if not low.startswith("http"):
        return True
    if any(n in low for n in _NOISE_SUBSTR):
        return True
    if any(p in low for p in _FB_BAD_PATH):
        return True
    qs = parse_qs(urlparse(u).query)
    for wkey in ("w", "width", "h", "height"):
        if wkey in qs:
            try:
                v = int(str(qs[wkey][0]).replace("px", ""))
                if v > 0 and v < 80:
                    return True
            except ValueError:
                pass
    m = _DIM_TINY_RE.search(u)
    if m:
        try:
            a, b = int(m.group(1)), int(m.group(2))
            if max(a, b) < 90:
                return True
        except ValueError:
            pass
    # Facebook tiny reaction icons in filename
    if "fbcdn.net" in low and re.search(r"\b\d{1,2}x\d{1,2}\b", low):
        return True
    return False


def _should_drop_news_article_image(url: str) -> bool:
    """Lọc ảnh không thuộc thân bài (logo, QC, icon...)."""
    if _should_drop_url(url, "news"):
        return True
    low = url.lower()
    if any(k in low for k in _NEWS_ARTICLE_JUNK_IN_URL):
        return True
    for frag in _JUNK_URL_FRAGMENTS_EXTRA:
        if frag in low:
            return True
    m = _DIM_TINY_RE.search(low)
    if m:
        try:
            a, b = int(m.group(1)), int(m.group(2))
            if max(a, b) < 120:
                return True
        except ValueError:
            pass
    return False


def _looks_like_vn_photo_caption(line: str) -> bool:
    s = (line or "").strip()
    if len(s) < 12 or len(s) > 320:
        return False
    low = s.lower()
    if "http://" in low or "https://" in low:
        return False
    if s.startswith("#") or s.startswith("![]"):
        return False
    hints = (
        "ảnh:",
        "ảnh :",
        "photo:",
        "nguồn:",
        "chụp:",
        "- ảnh",
        "– ảnh",
        "hình:",
        "— ảnh",
    )
    if any(h in low for h in hints):
        return True
    if len(s) > 90:
        openers = ("chiều ", "sáng ", "trưa ", "tối ", "theo ", "tại ", "khoảng ", "cùng ngày", "trở lại ")
        if any(low.startswith(o) for o in openers):
            return False
    return 12 <= len(s) <= 200


def _caption_line_after_image(lines: list[str], img_line_idx: int) -> str | None:
    for j in range(img_line_idx + 1, min(len(lines), img_line_idx + 5)):
        raw = lines[j].strip()
        if not raw:
            continue
        if _MD_IMG_RE.search(raw):
            break
        if raw.startswith("#"):
            break
        if _looks_like_vn_photo_caption(raw):
            return raw
    return None


def _extract_markdown_images_ordered(markdown: str, page_url: str) -> list[tuple[str, str | None]]:
    if not markdown:
        return []
    lines = markdown.splitlines()
    out: list[tuple[str, str | None]] = []
    for i, line in enumerate(lines):
        for m in _MD_IMG_RE.finditer(line.strip()):
            alt = (m.group(1) or "").strip()
            url = _normalize_url(m.group(2))
            if _text_is_ui_noise(alt):
                continue
            if not _strict_news_image_for_page(url, page_url):
                continue
            cap: str | None = None
            if alt and len(alt) >= 8 and not _text_is_ui_noise(alt):
                cap = alt
            line_cap = _caption_line_after_image(lines, i)
            if line_cap and not _text_is_ui_noise(line_cap):
                cap = line_cap
            out.append((url, cap))
    return out


def _article_body_images_from_html(html: str, page_url: str) -> list[tuple[str, str | None]]:
    if not html:
        return []
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []
    soup = BeautifulSoup(html[: min(len(html), 2_500_000)], "html.parser")
    selectors = (
        "#adm_article .cms-body",
        "#adm_article",
        "article.detail .detail-content",
        "article.detail",
        "article#article-content",
        ".detail-content",
        ".detail__content",
        ".detail-content-detail",
        ".cms-body",
        "article.post-content",
        "div.detail-content",
    )
    root = None
    for sel in selectors:
        root = soup.select_one(sel)
        if root:
            break
    if root is None:
        root = soup.select_one("main") or soup.body
    if root is None:
        return []
    results: list[tuple[str, str | None]] = []
    seen: set[str] = set()

    def add_src(src: str, caption: str | None, img_tag=None) -> None:
        u = _normalize_url(src)
        if img_tag is not None and _img_has_junk_ancestor(img_tag):
            return
        if not _strict_news_image_for_page(u, page_url):
            return
        dk = _dedupe_key(u)
        if dk in seen:
            return
        if _should_drop_news_article_image(u):
            return
        if caption and _text_is_ui_noise(caption):
            caption = None
        seen.add(dk)
        results.append((u, caption))

    for fig in root.find_all("figure"):
        img = fig.find("img")
        if not img:
            continue
        if _img_has_junk_ancestor(img):
            continue
        try:
            wv = int(str(img.get("width") or "").replace("px", "") or 0)
            if wv and wv < 64:
                continue
        except ValueError:
            pass
        src = _best_img_src_from_tag(img)
        if not src:
            continue
        fc = fig.find("figcaption")
        cap = fc.get_text(" ", strip=True) if fc else None
        add_src(src, cap, img)
    for img in root.find_all("img"):
        if img.find_parent("figure") is not None:
            continue
        if _img_has_junk_ancestor(img):
            continue
        try:
            wv = int(str(img.get("width") or "").replace("px", "") or 0)
            if wv and wv < 64:
                continue
        except ValueError:
            pass
        src = _best_img_src_from_tag(img)
        if not src:
            continue
        add_src(src, None, img)

    return results


def _meta_tags_images(html: str) -> list[tuple[str, str, str]]:
    """Returns (url, source_tag, confidence)."""
    if not html:
        return []
    out: list[tuple[str, str, str]] = []
    chunk = html[:900_000]
    for prop, src in (
        ("og:image", "og"),
        ("og:image:secure_url", "og"),
        ("twitter:image", "twitter"),
    ):
        for pat in (
            rf'<meta[^>]+property=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
            rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']{prop}["\']',
            rf'<meta[^>]+name=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
        ):
            for m in re.finditer(pat, chunk, re.I):
                u = _normalize_url(unescape(m.group(1)))
                if u.startswith("http") and not _should_drop_url(u, "any"):
                    out.append((u, src, "high"))
    # og:video:url
    for pat in (
        r'<meta[^>]+property=["\']og:video["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+property=["\']og:video:url["\'][^>]+content=["\']([^"\']+)["\']',
    ):
        for m in re.finditer(pat, chunk, re.I):
            u = _normalize_url(unescape(m.group(1)))
            if u.startswith("http"):
                out.append((u, "og", "high"))
    return out


def _scan_blob_urls(blob: str, platform: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    if not blob:
        return out
    for pat in (
        r"!\[[^\]]*\]\((https?://[^)]+)\)",
        r'(?:src|poster)=["\'](https?://[^"\']+)["\']',
        r'"(?:thumbnailUrl|display_url|thumbnail_src|cover)"\s*:\s*"([^"]+)"',
    ):
        for m in re.finditer(pat, blob, re.I):
            u = _normalize_url(m.group(1))
            if _should_drop_url(u, platform):
                continue
            if not (_IMAGE_EXT_RE.search(u) or _VIDEO_EXT_RE.search(u) or "fbcdn" in u.lower() or "cdninstagram" in u.lower()):
                continue
            out.append((u, "dom", "medium"))
    return out


def _dom_media_ok(platform: str, url: str) -> bool:
    """Extra gate for scraped DOM/CDN URLs (meta/og URLs skip this)."""
    low = url.lower()
    if platform == "facebook":
        if "fbcdn.net" in low or "scontent" in low or "fbsbx.com" in low:
            return bool(_IMAGE_EXT_RE.search(low) or "/v/t" in low or "stp=" in low or "jpg" in low or "webp" in low or "png" in low)
        # Rare: external preview image — keep if clearly an image file
        return bool(_IMAGE_EXT_RE.search(low))
    if platform == "instagram":
        return "cdninstagram" in low or "fbcdn" in low or "instagram" in low
    if platform == "tiktok":
        return "tiktokcdn" in low or "muscdn" in low or "byteoversea" in low or _IMAGE_EXT_RE.search(low)
    return True


def _news_image_url_plausible(u: str) -> bool:
    """Ảnh có vẻ là photo — không dùng prefix quá rộng như mọi hostname chứa 'cdn.'."""
    low = u.lower()
    if _IMAGE_EXT_RE.search(low) or _VIDEO_EXT_RE.search(low):
        return True
    return any(
        c in low
        for c in (
            "cdn.tuoitre",
            "cdn1.tuoitre",
            "static.mediacdn",
            "imagecdn.vnexpress",
            "s1cdn.com",
            "vnanet",
            "/resize/",
            "/zoom/",
            "zwcdn.",
            "thumbcdn",
        )
    )


def _strict_news_image_for_page(url: str, page_url: str) -> bool:
    """
    Siết thêm theo domain trang: Tuổi Trẻ chỉ CDN ảnh thật, không SVG/icon tài khoản/nghe đọc.
    """
    if not url:
        return False
    low = url.lower()
    if not _news_image_url_plausible(url):
        return False
    for frag in _JUNK_URL_FRAGMENTS_EXTRA:
        if frag in low:
            return False
    if any(w in low for w in ("avatar", "silhouette", "icon-user", "default-user", "no-image")):
        return False
    ph = (page_url or "").lower()
    if "tuoitre.vn" in ph:
        net = urlparse(url).netloc.lower()
        on_tt_cdn = any(
            x in net
            for x in (
                "tuoitre",
                "mediacdn",
                "s1cdn",
                "s2cdn",
                "static.mediacdn",
            )
        )
        has_ext = bool(_IMAGE_EXT_RE.search(low))
        sized = bool(re.search(r"\d{3,4}[xX\-_]\d{3,4}", low))
        if on_tt_cdn and (has_ext or sized):
            return True
        if on_tt_cdn and has_ext and "icon" not in low and "logo" not in low:
            return True
        return False
    return True


def extract_url_media(
    platform: str,
    markdown: str,
    raw_html: str,
    *,
    extra_image_urls: list[str] | None = None,
    max_items: int = 10,
    reading_order: bool = False,
    page_url: str | None = None,
) -> list[dict[str, Any]]:
    """
    Build media[] with type, url, optional caption, confidence, source.
    reading_order + news/web: chỉ ảnh trong thân bài (markdown → HTML article → tối đa 1 og),
    không quét toàn trang (tránh logo, QC, icon).
    """
    plat = (platform or "web").lower()
    seen: set[str] = set()
    ordered: list[dict[str, Any]] = []

    def push(url: str, mtype: str, source: str, confidence: str, caption: str | None = None) -> None:
        u = _normalize_url(url)
        if not u.startswith("http"):
            return
        dk = _dedupe_key(u)
        if dk in seen:
            return
        if _should_drop_url(u, plat):
            return
        if source in {"dom", "crawler_hint"} and plat in {"facebook", "instagram", "tiktok"}:
            if not _dom_media_ok(plat, u):
                return
        seen.add(dk)
        item: dict[str, Any] = {
            "type": mtype,
            "url": u,
            "source": source,
            "confidence": confidence,
        }
        if caption:
            item["caption"] = caption
        ordered.append(item)

    def push_article_image(url: str, source: str, confidence: str, caption: str | None = None) -> None:
        u = _normalize_url(url)
        if not u.startswith("http"):
            return
        if _VIDEO_EXT_RE.search(u.lower()):
            return
        purl = (page_url or "").strip()
        if not _strict_news_image_for_page(u, purl):
            return
        dk = _dedupe_key(u)
        if dk in seen:
            return
        if _should_drop_news_article_image(u):
            return
        if caption and _text_is_ui_noise(caption):
            caption = None
        seen.add(dk)
        item: dict[str, Any] = {
            "type": "image",
            "url": u,
            "source": source,
            "confidence": confidence,
        }
        if caption:
            item["caption"] = caption
        ordered.append(item)

    blob = "\n".join([markdown or "", raw_html or ""])

    # Facebook: không quét toàn bộ raw_html (sidebar / bài gợi ý → ảnh & URL nhiễu).
    if plat == "facebook":
        for url, src, conf in _meta_tags_images(raw_html or ""):
            mt = "video" if _VIDEO_EXT_RE.search(url.lower()) else "image"
            push(url, mt, src, conf)
        for url, caption in _extract_markdown_images_ordered(markdown or "", (page_url or "").strip()):
            push(url, "image", "markdown", "high", caption)
        if extra_image_urls:
            for u in extra_image_urls:
                nu = _normalize_url(u)
                if _should_drop_url(nu, plat):
                    continue
                push(nu, "image", "crawler_hint", "low")
        rank = {"high": 0, "medium": 1, "low": 2}
        ordered.sort(key=lambda x: (rank.get(x.get("confidence") or "low", 2), x["url"]))
        return ordered[:max_items]

    if reading_order and plat in {"news", "web"}:
        ordered.clear()
        seen.clear()
        pu = (page_url or "").strip()

        for url, cap in _extract_markdown_images_ordered(markdown or "", pu):
            push_article_image(url, "markdown", "high", cap)

        for url, cap in _article_body_images_from_html(raw_html or "", pu):
            push_article_image(url, "html_article", "medium", cap)

        if not ordered:
            for url, src, _conf in _meta_tags_images(raw_html or ""):
                if _VIDEO_EXT_RE.search(url.lower()):
                    continue
                push_article_image(url, src, "low", None)
                break

        if not ordered and extra_image_urls:
            for u in extra_image_urls:
                nu = _normalize_url(u)
                push_article_image(nu, "crawler_hint", "low", None)

        return ordered[:max_items]

    for url, src, conf in _meta_tags_images(raw_html or ""):
        mt = "video" if _VIDEO_EXT_RE.search(url.lower()) else "image"
        push(url, mt, src, conf)

    for url, src, conf in _scan_blob_urls(blob, plat):
        low = url.lower()
        mt = "video" if _VIDEO_EXT_RE.search(low) else "image"
        push(url, mt, src, conf)

    if extra_image_urls:
        for u in extra_image_urls:
            nu = _normalize_url(u)
            if _should_drop_url(nu, plat):
                continue
            push(nu, "image", "crawler_hint", "low")

    # Trim: prefer high confidence first
    rank = {"high": 0, "medium": 1, "low": 2}
    ordered.sort(key=lambda x: (rank.get(x.get("confidence") or "low", 2), x["url"]))
    return ordered[:max_items]


def extract_caption_from_og_title(html: str) -> str | None:
    for pat in (
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
    ):
        m = re.search(pat, html[:400_000] if html else "", re.I)
        if m:
            t = unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
            return t[:500] if len(t) > 3 else None
    return None
