"""
Trích luồng thân bài theo thứ tự DOM: đoạn → tiêu đề phụ → ảnh / video + chú thích,
chỉ trong vùng bài viết (không toolbar / avatar / sidebar / tin liên quan).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlparse

from backend.utils.url_media_heuristics import (
    _VIDEO_EXT_RE,
    _best_img_src_from_tag,
    _dedupe_key,
    _normalize_url,
    _should_drop_news_article_image,
    _strict_news_image_for_page,
    _tag_in_junk_zone,
    _text_is_ui_noise,
)

_MAX_ARTICLE_IMAGES_IN_FLOW = 36

_ARTICLE_ROOT_SELECTORS = (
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

_VNEXPRESS_ROOT_SELECTORS = (
    "#article-detail .fck_detail",
    ".page-detail.detail-container .fck_detail",
    "article.fck_detail",
    ".fck_detail",
)

_STRIP_UNDER_ROOT_SELECTORS = (
    "aside",
    "nav[data-component]",
    "nav.sidebar",
    "footer",
    "script",
    "style",
    "[id*='box_tinlq']",
    "[id*='tinlienquan']",
    "[id*='tin-lien-quan']",
    "[id*='tin_lien_quan']",
    "[class*='sidebar_1']",
    "[class*='sidebar_2']",
    "[class*='box-gold']",
    "[class*='gia-vang']",
    "[class*='gia_vang']",
    "[class*='gold-price']",
    "[class*='download-app']",
    "[class*='app-download']",
    "[class*='banner-app']",
    "[data-component*='sidebar']",
    "[aria-label*='Tải ứng dụng']",
    "[class*='box-quan-tam']",
    "[class*='box_quan_tam']",
    "[class*='item_quan_tam']",
    "[class*='box-link']",
    "[class*='box_link']",
    "[class*='link-title']",
    "[class*='same-category']",
    "[class*='same_category']",
    "[class*='tin-cung-chuyen-muc']",
    "[class*='block-related']",
    "[class*='related-news-inline']",
    "[class*='sponsor']",
    "[class*='tai-tro']",
)


def _noise_fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", " ".join((text or "").strip().split()))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# Tiêu đề widget trong thân / cuối bài — chỉ cụm rõ ràng (tránh cắt nhầm "liên quan đến…").
_WIDGET_HEADING_EXACT_FOLD = frozenset(
    {_noise_fold(t) for t in ("Có thể bạn quan tâm", "Tin cùng chuyên mục", "Tin liên quan", "Bài liên quan")}
)

_WIDGET_HEADING_PREFIX_FOLD: tuple[str, ...] = (
    _noise_fold("Xem thêm về"),
    _noise_fold("Xem them ve"),
)


def _matches_widget_heading_text(folded: str, txt: str) -> bool:
    if folded in _WIDGET_HEADING_EXACT_FOLD:
        return True
    if any(folded.startswith(p) for p in _WIDGET_HEADING_PREFIX_FOLD):
        return True
    # "Đọc thêm" đứng một mình (tiêu đề widget), không khớp câ trong bài.
    if folded == _noise_fold("Đọc thêm") and len(txt) <= 52:
        return True
    return False


def _strip_widget_sections_after_heading(root) -> None:
    """Gỡ khối 'Có thể bạn quan tâm' / 'Xem thêm về' / 'Tin cùng chuyên mục'…"""
    if root is None:
        return
    for el in list(root.find_all(["h2", "h3", "h4", "p", "strong", "span", "div"])):
        txt = el.get_text(" ", strip=True)
        if len(txt) > 180:
            continue
        folded = _noise_fold(txt)
        if not _matches_widget_heading_text(folded, txt):
            continue

        hints = (
            "box",
            "item",
            "related",
            "reco",
            "aside",
            "banner",
            "sponsor",
            "link-title",
            "quan-tam",
            "more-news",
            "same-cat",
            "tin-cung",
            "tag-keyword",
            "keywords",
            "outline",
            "submenu",
            "widget",
            "tag-list",
            "wrap-tinlc",
            "sticky",
            "credit",
            "advance",
            "commercial",
            "prm",
            "promo",
        )
        node = el
        target = None
        for _ in range(10):
            p = node.parent
            if not p or p is root:
                break
            node = p
            cls = " ".join(node.get("class") or []).lower()
            pid = (node.get("id") or "").lower()
            nm = (node.name or "").lower()
            if nm in ("div", "section", "aside", "fieldset", "figure") and any(
                (h in cls or h in pid) for h in hints
            ):
                target = node
                break
        if target is None:
            node = el
            for _ in range(3):
                parent = node.parent
                if not parent or parent is root:
                    break
                node = parent
            target = node
        if target is not root:
            try:
                target.decompose()
            except Exception:
                continue


_FOOTER_LINK_ROW_CLASS_SUBSTR = (
    "article-tags",
    "article_tag",
    "tags-list",
    "tag-list",
    "keywords",
    "keyword-list",
    "box-tags",
    "detail-tags",
    "entry-tags",
    "post-tags",
    "link-bottom",
    "footer-links",
    "tag-keyword",
    "list-tag",
    "box-keyword",
)

# iframe rác / quảng cáo
_IFRAME_JUNK_SUBSTR = (
    "doubleclick",
    "googletagmanager",
    "googleadservices",
    "facebook.com/tr",
    "analytics",
    "admicro",
    "ads?",
)

_SIDEBAR_NEEDLE_SUBSTR = (
    "giá vàng miếng",
    "vng lãi",
    "phú mỹ hưng",
)

def _host_is_vnexpress(page_url: str) -> bool:
    try:
        n = (urlparse(page_url).hostname or "").lower().replace("www.", "")
    except Exception:
        return False
    return n.endswith("vnexpress.net")


def _article_root(soup, page_url: str = "") -> Any:
    """Ưu tiên khối thân VnExpress (.fck_detail) để không lấy cả wrapper chứa sidebar."""
    if _host_is_vnexpress(page_url):
        for sel in _VNEXPRESS_ROOT_SELECTORS:
            hit = soup.select_one(sel)
            if hit:
                return hit
    for sel in _ARTICLE_ROOT_SELECTORS:
        hit = soup.select_one(sel)
        if hit:
            return hit
    return soup.select_one("main") or soup.body


def _strip_junk_below_root(root) -> None:
    """Loại subtree sidebar / QC / iframe rác trong phạm vi root đã chọn."""
    if root is None:
        return
    for sel in _STRIP_UNDER_ROOT_SELECTORS:
        for node in list(root.select(sel)):
            node.decompose()
    _strip_widget_sections_after_heading(root)
    for iframe in list(root.find_all("iframe")):
        src = (iframe.get("src") or iframe.get("data-src") or "").strip().lower()
        if not src or any(j in src for j in _IFRAME_JUNK_SUBSTR):
            iframe.decompose()
            continue


def _mozilla_readability_html(html: str, page_url: str) -> str | None:
    """
    Fallback khi root chọn vẫn lẫn sidebar: Mozilla Readability (readability-lxml + lxml).
    Cài tùy chọn: pip install readability-lxml (trên Windows/Python mới cần wheel lxml có sẵn).
    """
    if not html or len(html.strip()) < 400:
        return None
    try:
        from readability.readability import Document
    except ImportError:
        return None
    chunk = html[: min(len(html), 4_500_000)]
    try:
        try:
            doc = Document(chunk, url=page_url or None)
        except TypeError:
            doc = Document(chunk)
        out = doc.summary()
        return str(out).strip() or None
    except Exception:
        return None


def _photo_div_classes(cls: str) -> bool:
    low = (cls or "").lower()
    keys = (
        "detail-photo",
        "detail_photo",
        "article-photo",
        "cms-photo",
        "vdc-photo",
        "photo-inline",
        "detail-img",
        "sortmask",
        "vcsortmask",
        "embed-photo",
        "main-photo",
        "detail-image",
        "photo-media",
        "video-player",
        "video-player-wrapper",
        "embed-responsive",
        "ratio-16x9",
        "article-video",
        "detail-video",
        "media-video",
        "box-video",
    )
    return any(k in low for k in keys)


def _paragraph_is_related_teaser(text: str) -> bool:
    """Gợn ý tin khác / nút Đọc ngay trong luồng — không phải đoạn thân bài."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) < 10:
        return False
    low = t.lower()
    if re.search(r"\bđọc ngay\b\s*$", low) and len(t) <= 420:
        return True
    if re.search(r"\bread now\b\s*$", low, re.I) and len(t) <= 420:
        return True
    if re.match(r"^xem thêm\s*[:：]\s*", low) and len(t) <= 320:
        return True
    if "đọc ngay" in low and t.count(".") <= 1 and len(t) <= 280:
        return True
    return False


def _paragraph_is_finance_sidebar_noise(text: str) -> bool:
    """Ticker / teaser Kinh doanh sidebar (VNExpress) — thường ngắn, không phải thân bài."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) > 320:
        return False
    low = t.lower()
    if "giá vàng miếng" in low or "gia vang miec" in low:
        return True
    if "phú mỹ hưng" in low or "phu my hung" in low:
        return True
    if "vng" in low and "lãi" in low:
        return True
    return False


def _paragraph_is_widget_heading_or_sponsor_line(text: str) -> bool:
    """Dòng tiêu đề widget còn sót / chữ 'Tài trợ' trong khối QC."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if len(t) < 4:
        return False
    folded = _noise_fold(t)
    if _matches_widget_heading_text(folded, t):
        return True
    # Chỉ dòng dạng "… | Tài trợ …" / credit QC — không khớp câu báo có từ "tài trợ" trong thân chữ.
    if len(t) < 260 and "|" in t and ("tai tro" in folded or "tài trợ" in (text or "").lower()):
        return True
    return False


def _paragraph_should_skip(text: str) -> bool:
    return (
        _paragraph_is_related_teaser(text)
        or _paragraph_is_finance_sidebar_noise(text)
        or _paragraph_is_widget_heading_or_sponsor_line(text)
    )


def _looks_link_only(text: str) -> bool:
    t = (text or "").strip()
    if len(t) > 60:
        return False
    if re.fullmatch(r"https?://\S+", t):
        return True
    if len(t) < 36 and "http://" in t and t.count(" ") <= 3:
        return True
    return False


def _element_is_footer_link_or_tags_row(el) -> bool:
    """Khối tag / menu link cuối bài — không dùng font thân bài."""
    blob = " ".join(el.get("class") or []).lower()
    if any(s in blob for s in _FOOTER_LINK_ROW_CLASS_SUBSTR):
        return True
    par = el.parent
    if par:
        pblob = " ".join(par.get("class") or []).lower()
        if any(s in pblob for s in _FOOTER_LINK_ROW_CLASS_SUBSTR):
            return True
    links = el.find_all("a", href=True)
    if len(links) >= 4:
        text = el.get_text(" ", strip=True)
        if len(text) < 900:
            return True
    return False


def _extract_inline_links(el) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for a in el.find_all("a", href=True):
        raw = (a.get("href") or "").strip()
        if not raw or raw.startswith("#") or raw.lower().startswith("javascript:"):
            continue
        lab = a.get_text(" ", strip=True)
        if not lab or len(lab) > 200:
            continue
        if raw.startswith("http"):
            href = _normalize_url(raw)
        elif raw.startswith("//"):
            href = _normalize_url("https:" + raw)
        else:
            continue
        if href.startswith("http"):
            out.append({"href": href, "label": lab})
    return out


def _caption_from_photo_div(div) -> str | None:
    for sel in (
        "figcaption",
        "span.caption",
        "p.caption",
        "div.caption",
        "p.PhotoCaption",
        "div.PhotoCaption",
        "span[class*='Caption']",
        "div[class*='caption']",
    ):
        el = div.select_one(sel)
        if el:
            txt = el.get_text(" ", strip=True)
            if txt and len(txt) >= 4 and not _text_is_ui_noise(txt):
                return txt
    img = div.find("img")
    if img:
        sib = img.find_next_sibling()
        if sib and getattr(sib, "name", None) in ("span", "p", "div", "em"):
            txt = sib.get_text(" ", strip=True)
            if txt and 6 <= len(txt) <= 420 and not _text_is_ui_noise(txt):
                return txt
    return None


def _iframe_is_article_embed(src: str, page_url: str = "") -> bool:
    raw = (src or "").strip()
    low = raw.lower()
    if not low.startswith("http"):
        return False
    if any(j in low for j in _IFRAME_JUNK_SUBSTR):
        return False
    try:
        pu = urlparse(page_url or "")
        su = urlparse(raw)
        if pu.netloc:
            pn = pu.netloc.lower().replace("www.", "")
            sn = su.netloc.lower().replace("www.", "")
            if sn == pn and any(
                x in (su.path or "").lower() for x in ("/video", "/embed", "/player", "/iframe", "/media")
            ):
                return True
    except Exception:
        pass
    ok_hints = (
        "youtube.com",
        "youtube-nocookie",
        "youtu.be",
        "player.vimeo",
        "vimeo.com/video",
        "dailymotion.com/embed",
        "facebook.com/plugins/video",
        "facebook.com/plugins/post",
        "platform.twitter.com",
        "syndication.twitter.com",
        "tiktok.com/embed",
        "jwplayer",
        "jwplatform.com",
        "brightcove",
        "megaphone.fm",
        "instagram.com/embed",
    )
    if any(h in low for h in ok_hints):
        return True
    path_fragments = ("/embed/", "/embed?", "embed.html", "/video/embed", "/iframe/", "/player/")
    return any(e in low for e in path_fragments)


def _video_provider(url: str) -> str:
    low = url.lower()
    if "youtube.com" in low or "youtu.be" in low:
        return "youtube"
    if "vimeo" in low:
        return "vimeo"
    if "facebook.com" in low and "video" in low:
        return "facebook"
    if "twitter" in low or "platform.twitter" in low:
        return "twitter"
    if "tiktok" in low:
        return "tiktok"
    if "dailymotion" in low:
        return "dailymotion"
    return "unknown"


def _count_body_paragraphs(blocks: list[dict[str, Any]]) -> int:
    return sum(
        1
        for b in blocks
        if b.get("type") == "paragraph" and b.get("variant") != "meta_links"
    )


def _flow_has_sidebar_needles(blocks: list[dict[str, Any]]) -> bool:
    parts: list[str] = []
    for b in blocks:
        if b.get("type") != "paragraph":
            continue
        parts.append((b.get("text") or "").lower())
    blob = "\n".join(parts)
    return any(n in blob for n in _SIDEBAR_NEEDLE_SUBSTR)


def _post_trim_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for b in blocks:
        if b.get("type") != "paragraph":
            out.append(b)
            continue
        txt = (b.get("text") or "").strip()
        if len(txt) < 12:
            continue
        if _looks_link_only(txt):
            continue
        if _paragraph_should_skip(txt):
            continue
        bb = dict(b)
        bb["text"] = txt
        out.append(bb)
    return out


def _collect_blocks_from_root(root, page_url: str, img_cap: int) -> list[dict[str, Any]]:
    """Quét một DOM subtree đã được trim (BeautifulSoup Tag)."""
    if root is None:
        return []
    blocks: list[dict[str, Any]] = []
    seen_img: set[str] = set()
    seen_video: set[str] = set()
    processed_el: set[int] = set()
    n_img_added = [0]

    def push_image(img_tag, caption_hint: str | None = None) -> None:
        if n_img_added[0] >= img_cap:
            return
        raw = _best_img_src_from_tag(img_tag)
        if not raw:
            return
        u = _normalize_url(raw)
        if not u.startswith("http"):
            return
        if _tag_in_junk_zone(img_tag):
            return
        if not _strict_news_image_for_page(u, page_url):
            return
        if _should_drop_news_article_image(u):
            return
        dk = _dedupe_key(u)
        if dk in seen_img:
            return
        try:
            wv = int(str(img_tag.get("width") or "").replace("px", "") or 0)
            if wv and wv < 48:
                return
        except ValueError:
            pass
        seen_img.add(dk)
        n_img_added[0] += 1
        cap = caption_hint
        if cap and _text_is_ui_noise(cap):
            cap = None
        blocks.append({"type": "image", "url": u, "caption": cap})

    def push_iframe(tag, caption_hint: str | None = None) -> None:
        raw = (tag.get("src") or tag.get("data-src") or "").strip()
        if not raw:
            return
        u = _normalize_url(raw)
        if not u.startswith("http"):
            return
        if _tag_in_junk_zone(tag):
            return
        if not _iframe_is_article_embed(u, page_url):
            return
        dk = _dedupe_key(u)
        if dk in seen_video:
            return
        seen_video.add(dk)
        cap = caption_hint
        if cap and _text_is_ui_noise(cap):
            cap = None
        blocks.append(
            {
                "type": "video",
                "url": u,
                "embed_kind": "iframe",
                "provider": _video_provider(u),
                "caption": cap,
            }
        )

    def push_html5_video(tag, caption_hint: str | None = None) -> None:
        src = None
        for s in tag.find_all("source"):
            v = (s.get("src") or "").strip()
            if v and _VIDEO_EXT_RE.search(v.lower()):
                src = _normalize_url(v)
                break
        if not src:
            v = (tag.get("src") or "").strip()
            if v:
                src = _normalize_url(v)
        if not src or not src.startswith("http"):
            return
        if _tag_in_junk_zone(tag):
            return
        if _dedupe_key(src) in seen_video:
            return
        seen_video.add(_dedupe_key(src))
        cap = caption_hint
        if cap and _text_is_ui_noise(cap):
            cap = None
        blocks.append(
            {
                "type": "video",
                "url": src,
                "embed_kind": "html5",
                "provider": "file",
                "caption": cap,
            }
        )

    for el in root.find_all(
        ["p", "figure", "h2", "h3", "h4", "blockquote", "div", "iframe", "video"],
        recursive=True,
    ):
        if _tag_in_junk_zone(el):
            continue

        if id(el) in processed_el:
            continue

        if el.name == "p":
            if el.find_parent("figure"):
                continue
            if el.find_parent("blockquote"):
                continue
            par = el.parent
            if par:
                pcl = " ".join(par.get("class") or []).lower()
                if _photo_div_classes(pcl):
                    continue
            text = el.get_text(" ", strip=True)
            if len(text) < 12:
                continue
            if _paragraph_should_skip(text):
                continue
            pcl = " ".join(el.get("class") or []).lower()
            variant = None
            if any(x in pcl for x in ("sapo", "detail-sapo", "sapo-detail", "lead", "article-sapo")):
                variant = "sapo"
            elif _element_is_footer_link_or_tags_row(el):
                variant = "meta_links"
            item: dict[str, Any] = {"type": "paragraph", "text": text}
            if variant:
                item["variant"] = variant
            if variant == "meta_links":
                links = _extract_inline_links(el)
                if links:
                    item["links"] = links
            blocks.append(item)

        elif el.name in ("h2", "h3", "h4"):
            text = el.get_text(" ", strip=True)
            if len(text) < 2:
                continue
            if _paragraph_should_skip(text):
                continue
            blocks.append({"type": "heading", "text": text})

        elif el.name == "blockquote":
            text = el.get_text(" ", strip=True)
            if len(text) < 16:
                continue
            if _paragraph_should_skip(text):
                continue
            blocks.append({"type": "paragraph", "variant": "quote", "text": text})

        elif el.name == "figure":
            fc = el.find("figcaption")
            cap = fc.get_text(" ", strip=True) if fc else None
            iframe = el.find("iframe")
            vid = el.find("video")
            img = el.find("img")
            if iframe and (iframe.get("src") or iframe.get("data-src") or "").strip():
                processed_el.add(id(iframe))
                push_iframe(iframe, cap)
            elif vid:
                processed_el.add(id(vid))
                push_html5_video(vid, cap)
            elif img:
                push_image(img, cap)

        elif el.name == "iframe":
            push_iframe(el, None)

        elif el.name == "video":
            push_html5_video(el, None)

        elif el.name == "div":
            cls = " ".join(el.get("class") or [])
            if not _photo_div_classes(cls):
                continue
            inner_fig = el.find("figure")
            iframe = el.find("iframe")
            vid = el.find("video")
            img = inner_fig.find("img") if inner_fig else el.find("img")
            cap = _caption_from_photo_div(el)
            if iframe and (iframe.get("src") or iframe.get("data-src") or "").strip():
                processed_el.add(id(iframe))
                push_iframe(iframe, cap)
            elif vid:
                processed_el.add(id(vid))
                push_html5_video(vid, cap)
            elif img:
                push_image(img, cap)

    return _post_trim_blocks(blocks)


def extract_article_flow_from_html(html: str, page_url: str) -> list[dict[str, Any]]:
    """Trả về các block: paragraph | heading | image | video."""
    if not (html or "").strip():
        return []
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []

    soup = BeautifulSoup(html[: min(len(html), 3_000_000)], "html.parser")
    root = _article_root(soup, page_url)
    if root is None:
        return []
    _strip_junk_below_root(root)
    blocks = _collect_blocks_from_root(root, page_url, _MAX_ARTICLE_IMAGES_IN_FLOW)

    need_fb = (
        _count_body_paragraphs(blocks) < 2
        or _flow_has_sidebar_needles(blocks)
    )
    if need_fb:
        rb = _mozilla_readability_html(html, page_url)
        if rb:
            soup_b = BeautifulSoup(rb[: min(len(rb), 2_800_000)], "html.parser")
            body = soup_b.body or soup_b
            fb_blocks = _collect_blocks_from_root(body, page_url, _MAX_ARTICLE_IMAGES_IN_FLOW)
            pn0 = _count_body_paragraphs(blocks)
            pn1 = _count_body_paragraphs(fb_blocks)
            junk0 = _flow_has_sidebar_needles(blocks)
            junk1 = _flow_has_sidebar_needles(fb_blocks)
            prefer = (
                (not junk1 and junk0)
                or (pn1 > pn0)
                or (pn1 >= 2 and pn0 < 2)
            )
            if prefer and fb_blocks:
                blocks = fb_blocks

    return blocks
