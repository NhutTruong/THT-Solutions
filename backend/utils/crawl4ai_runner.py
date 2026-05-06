import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import requests

from backend.config import settings
from backend.utils.facebook_crawl import normalize_facebook_crawl_url

logger = logging.getLogger(__name__)

_MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; SM-S908B) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Mobile Safari/537.36"
)


class Crawl4aiError(RuntimeError):
    pass


def _is_facebook_post_like_url(url: str) -> bool:
    u = (url or "").lower()
    if "facebook.com" not in u and "fb.com" not in u:
        return False
    post_markers = (
        "/posts/",
        "story_fbid=",
        "/permalink/",
        "/videos/",
        "/reel/",
        "photo.php?fbid=",
        "/photos/",
        "comment_id=",
    )
    return any(m in u for m in post_markers)


def _strip_fb_redirect_url(u: str) -> str:
    u = (u or "").strip().replace("&amp;", "&")
    return u


def unwrap_facebook_tracking_url(url: str) -> str:
    """
    Chuỗi redirect l.facebook.com / lm.facebook.com (l.php?u=...) → URL bài viết thật.
    Crawl4AI với URL tracking thường trả markdown rỗng.
    """
    u = (url or "").strip()
    if not u:
        return u
    low = u.lower()
    if "l.facebook.com" not in low and "lm.facebook.com" not in low:
        return u
    try:
        parsed = urlparse(u)
        qs = parse_qs(parsed.query)
        for key in ("u", "url", "next"):
            if key not in qs or not qs[key]:
                continue
            inner = unquote(qs[key][0].strip())
            if inner.startswith("http") and "facebook" in inner.lower():
                return unwrap_facebook_tracking_url(inner)
    except Exception:
        pass
    return u


def _is_usable_fb_canonical(u: str) -> bool:
    """URL thật của bài viết (không phải shell /share/p/... hay trang chủ)."""
    if not u or not u.startswith("http"):
        return False
    low = u.lower()
    if "facebook.com" not in low and "fb.com" not in low:
        return False
    if re.search(r"/share/[pr]/", low):
        return False
    try:
        p = urlparse(u)
        path = (p.path or "").strip("/")
        q = (p.query or "").lower()
        # Tránh og:url trỏ về facebook.com/ hoặc link quá ngắn / sai
        if not path and "story_fbid" not in q and "fbid" not in q and "v=" not in q:
            return False
        if path and len(path) < 3 and "story_fbid" not in q:
            return False
    except Exception:
        return False
    return True


def _extract_fb_canonical_from_share_html(html: str) -> str | None:
    """
    Facebook hay trả 200 cho /share/p/... (không redirect HTTP); permalink nằm trong og:url / canonical / link posts.
    """
    if not html or len(html) < 80:
        return None

    for pat in (
        r'property=["\']og:url["\'][^>]+content=["\']([^"\']+)["\']',
        r'content=["\']([^"\']+)["\'][^>]+property=["\']og:url["\']',
    ):
        m = re.search(pat, html, re.I)
        if m:
            cand = _strip_fb_redirect_url(m.group(1))
            if _is_usable_fb_canonical(cand):
                return cand

    for pat in (
        r'rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        r'href=["\']([^"\']+)["\'][^>]+rel=["\']canonical["\']',
    ):
        m = re.search(pat, html, re.I)
        if m:
            cand = _strip_fb_redirect_url(m.group(1))
            if _is_usable_fb_canonical(cand):
                return cand

    # permalink / posts / story_fbid trong HTML (khi meta thiếu)
    for pat in (
        r'"(https?://(?:www\.|web\.|m\.)?facebook\.com/[^"/\s]+/posts/[^"?\s]+(?:\?[^"\s]*)?)',
        r'"(https?://(?:www\.|web\.|m\.)?facebook\.com/permalink\.php\?[^"\s]+)',
        r'"(https?://(?:www\.|web\.|m\.)?facebook\.com/story\.php\?[^"\s]+)',
        r'href="(https?://(?:www\.|web\.|m\.)?facebook\.com/[^"\s]*(?:story_fbid|fbid)=\d+[^"\s]*)',
    ):
        m = re.search(pat, html, re.I)
        if m:
            cand = _strip_fb_redirect_url(m.group(1))
            if _is_usable_fb_canonical(cand):
                return cand.split("&amp;")[0]

    return None


def _unescape_fb_embedded_url(s: str) -> str:
    return (s or "").replace("\\/", "/").replace("\\u0025", "%").strip()


def _extract_fb_url_from_json_scripts(html: str) -> str | None:
    """Một số trang share nhúng permalink trong JSON (canonical_url, story URL)."""
    if not html or len(html) < 200:
        return None
    for pat in (
        r'"canonical_url"\s*:\s*"(https:\\/\\/[^"]+)"',
        r'"permalink_url"\s*:\s*"(https:\\/\\/[^"]+)"',
        r'"share_scoped_thread_key"\s*:\s*"(https:\\/\\/[^"]+)"',
        r'"url"\s*:\s*"(https:\\/\\/www\.facebook\.com\\/[^"]+/(?:posts|story\.php|permalink\.php)[^"]*)"',
    ):
        m = re.search(pat, html, re.I)
        if m:
            cand = _unescape_fb_embedded_url(m.group(1))
            if _is_usable_fb_canonical(cand):
                return cand
    return None


def expand_facebook_share_url(url: str) -> str:
    """
    Link facebook.com/share/... / fb.com/share/... → permalink (HTTP redirect hoặc og:url trong HTML).
    """
    u = (url or "").strip()
    low = u.lower()
    if "/share/" not in low:
        return u
    if "facebook.com" not in low and "fb.com" not in low:
        return u

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }
    ck = (settings.FACEBOOK_COOKIE or "").strip()
    if ck:
        headers["Cookie"] = ck
    try:
        r = requests.get(u, headers=headers, timeout=22, allow_redirects=True)
        final = _strip_fb_redirect_url(r.url or "")
        final = unwrap_facebook_tracking_url(final)
        html = r.text or ""
        low_final = final.lower()

        # Redirect HTTP đã bỏ /share/
        if "facebook.com" in low_final or "fb.com" in low_final:
            if "/share/" not in low_final and len(final) < 12000:
                logger.info("expand_facebook_share_url (redirect) → %s...", final[:120])
                return final

        parsed = _extract_fb_canonical_from_share_html(html)
        if parsed:
            parsed = unwrap_facebook_tracking_url(parsed)
            logger.info("expand_facebook_share_url (HTML) → %s...", parsed[:120])
            return parsed

        parsed_js = _extract_fb_url_from_json_scripts(html)
        if parsed_js:
            parsed_js = unwrap_facebook_tracking_url(parsed_js)
            logger.info("expand_facebook_share_url (JSON) → %s...", parsed_js[:120])
            return parsed_js

        # Thử m.facebook.com — hay redirect sang story.php / bỏ /share/
        if "/share/" in low_final or "/share/" in u.lower():
            try:
                m_url = re.sub(
                    r"https?://(www\.|web\.)?facebook\.com",
                    "https://m.facebook.com",
                    u,
                    count=1,
                    flags=re.I,
                )
                r2 = requests.get(
                    m_url,
                    headers={
                        **headers,
                        "User-Agent": _MOBILE_UA,
                    },
                    timeout=22,
                    allow_redirects=True,
                )
                final_m = unwrap_facebook_tracking_url(_strip_fb_redirect_url(r2.url or ""))
                low_m = final_m.lower()
                if "facebook.com" in low_m and "/share/" not in low_m and len(final_m) < 12000:
                    logger.info("expand_facebook_share_url (m-site redirect) → %s...", final_m[:120])
                    return final_m
                parsed_m = _extract_fb_canonical_from_share_html(r2.text or "")
                if parsed_m:
                    return unwrap_facebook_tracking_url(parsed_m)
                parsed_m2 = _extract_fb_url_from_json_scripts(r2.text or "")
                if parsed_m2:
                    return unwrap_facebook_tracking_url(parsed_m2)
            except Exception as exc_m:
                logger.info("expand_facebook_share_url m.facebook: %s", exc_m)

        if "facebook.com" in low_final or "fb.com" in low_final:
            if "/share/" not in low_final and len(final) < 12000:
                return final
    except Exception as exc:
        logger.info("expand_facebook_share_url skipped: %s", exc)
    return u


def _resolve_crawl4ai_python() -> str:
    python_path = (settings.CRAWL4AI_PYTHON or "").strip()
    if python_path:
        return python_path
    raise Crawl4aiError(
        "CRAWL4AI_PYTHON chưa được cấu hình. "
        "Hãy trỏ tới python.exe của venv crawl4ai."
    )


def _resolve_optional_file(path_value: str) -> str:
    raw = (path_value or "").strip()
    if not raw:
        return ""
    p = Path(raw).expanduser()
    if p.is_file():
        return str(p.resolve())
    if not p.is_absolute():
        repo_root = Path(__file__).resolve().parents[2]
        candidate = (repo_root / p).resolve()
        if candidate.is_file():
            return str(candidate)
    return str(p.resolve()) if p.is_absolute() else ""


def _resolve_fb_storage_for_crawl() -> str:
    """
    Resolve Facebook storage state for Crawl4AI.
    Priority:
    1) settings.FACEBOOK_STORAGE_STATE
    2) backend/facebook_storage_state.json (default local path)
    """
    configured = _resolve_optional_file(getattr(settings, "FACEBOOK_STORAGE_STATE", None) or "")
    if configured:
        return configured
    try:
        default_path = (Path(__file__).resolve().parents[1] / "facebook_storage_state.json").resolve()
        if default_path.is_file():
            return str(default_path)
    except Exception:
        pass
    return ""


# Facebook: scroll + JS bấm "Xem thêm bình luận" (một dòng, tránh lồng \"\"\" )
_CRAWL4AI_SCRIPT = r"""
import asyncio, json, os, sys
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig

_FB_EXPAND_JS = (
    '(() => { '
    'for (let i = 0; i < 36; i++) { '
    'document.querySelectorAll(\'[role="button"],[role="link"]\').forEach(function (el) { '
    'var t = (el.innerText || "").trim(); '
    'if (t.length < 2 || t.length > 90) return; '
    'if (/View \\d+ more|See more|more comment|previous comment|Most relevant|All comments|Newest|Xem thêm|Hiển thị|bình luận trước|Phù hợp nhất|Tất cả bình luận|Mới nhất|Xem thêm phản hồi/i.test(t)) '
    '{ try { el.click(); } catch (e) {} } '
    '}); '
    'window.scrollBy(0, 1200); '
    '} '
    '})();'
)

_SOCIAL_EXPAND_JS = (
    '(() => { '
    'var re=/View \\d+|more comments|more replies|See more|Show more|Hiển thị|Xem thêm|phản hồi|replies|Load more/i; '
    'for (let i = 0; i < 58; i++) { '
    'document.querySelectorAll(\'button,[role="button"],span,a\').forEach(function (el) { '
    'var t=(el.innerText||"").trim(); if (t.length>2 && t.length<140 && re.test(t)) { try{el.click();}catch(e){} } '
    '}); '
    'window.scrollBy(0, 1600); '
    'try { window.scrollTo(0, Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)); } catch(e){} '
    '} '
    '})();'
)

async def main():
    url = sys.argv[1]
    mode = (sys.argv[2] if len(sys.argv) > 2 else "web") or "web"
    if mode == "fb":
        storage = (os.environ.get("REPUTA_FB_STORAGE") or "").strip()
        bc_kwargs = {
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "viewport_width": 1280,
            "viewport_height": 900,
        }
        if storage and os.path.isfile(storage):
            bc_kwargs["storage_state"] = storage
        ck = (os.environ.get("FACEBOOK_COOKIE") or "").strip()
        if ck:
            bc_kwargs["headers"] = {"Cookie": ck}
        browser_config = BrowserConfig(**bc_kwargs)
        demo1 = (os.environ.get("REPUTA_FB_DEMO1_STYLE", "true") or "").lower() in ("1", "true", "yes")
        if demo1:
            # Reputa-Demo1: đơn giản — markdown [Tên](url) bình luận ổn định hơn, ít DOM bị magic/js làm vỡ
            raw_steps = int(os.environ.get("REPUTA_FB_SCROLL_STEPS", "55"))
            fb_steps = max(12, min(raw_steps, 120))
            run_config = CrawlerRunConfig(
                page_timeout=240000,
                delay_before_return_html=8.0,
                locale="vi-VN",
                scan_full_page=True,
                scroll_delay=0.55,
                max_scroll_steps=fb_steps,
                simulate_user=True,
                js_code=_FB_EXPAND_JS,
            )
        else:
            unlimited = (os.environ.get("REPUTA_FB_UNLIMITED_SCROLL", "") or "").lower() in ("1", "true", "yes")
            raw_steps = int(os.environ.get("REPUTA_FB_SCROLL_STEPS", "90"))
            if unlimited:
                fb_steps = max(12, min(raw_steps, 500))
            else:
                fb_steps = max(12, min(raw_steps, 350))
            no_expand_js = (os.environ.get("REPUTA_FB_NO_EXPAND_JS", "") or "").lower() in ("1", "true", "yes")
            rc_kwargs = {
                "page_timeout": 300000,
                "delay_before_return_html": 12.0,
                "locale": "vi-VN",
                "scan_full_page": True,
                "scroll_delay": 0.42,
                "max_scroll_steps": fb_steps,
                "simulate_user": True,
                "magic": True,
                "remove_overlay_elements": True,
            }
            if not no_expand_js:
                rc_kwargs["js_code"] = _FB_EXPAND_JS
            run_config = CrawlerRunConfig(**rc_kwargs)
        async with AsyncWebCrawler(config=browser_config) as crawler:
            result = await crawler.arun(url=url, config=run_config)
    elif mode == "social":
        raw_steps = int(os.environ.get("REPUTA_SOCIAL_SCROLL_STEPS", "96"))
        soc_steps = max(24, min(raw_steps, 165))
        browser_config = BrowserConfig(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport_width=1280,
            viewport_height=960,
        )
        run_config = CrawlerRunConfig(
            page_timeout=260000,
            delay_before_return_html=9.0,
            locale="en-US",
            scan_full_page=True,
            scroll_delay=0.55,
            max_scroll_steps=soc_steps,
            simulate_user=True,
            js_code=_SOCIAL_EXPAND_JS,
        )
        async with AsyncWebCrawler(config=browser_config) as crawler:
            result = await crawler.arun(url=url, config=run_config)
    else:
        browser_config = BrowserConfig(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport_width=1280,
            viewport_height=1000,
        )
        run_config = CrawlerRunConfig(
            page_timeout=180000,
            delay_before_return_html=5.0,
            locale="vi-VN",
            scan_full_page=True,
            scroll_delay=0.7,
            max_scroll_steps=35,
            simulate_user=True,
        )
        async with AsyncWebCrawler(config=browser_config) as crawler:
            result = await crawler.arun(url=url, config=run_config)
    raw_html = (
        getattr(result, "html", None)
        or getattr(result, "cleaned_html", None)
        or getattr(result, "fit_html", None)
        or ""
    )
    if isinstance(raw_html, str) and len(raw_html) > 1_800_000:
        raw_html = raw_html[:1_800_000]
    payload = {
        "url": url,
        "title": getattr(result, "title", "") or "",
        "markdown": getattr(result, "markdown", "") or "",
        "raw_html": raw_html if isinstance(raw_html, str) else "",
    }
    print(json.dumps(payload, ensure_ascii=False))

if __name__ == "__main__":
    asyncio.run(main())
"""


def _crawl_argv_mode(fetch_url: str, is_fb: bool) -> str:
    """Subprocess argv: fb | social (Instagram/TikTok) | web."""
    if is_fb:
        return "fb"
    low = (fetch_url or "").lower()
    if "instagram.com" in low or "tiktok.com" in low:
        return "social"
    return "web"


def crawl4ai_url(
    url: str,
    timeout: int = 90,
    *,
    facebook_force_enhanced: bool = False,
    facebook_scroll_steps: int | None = None,
    **kwargs: Any,
) -> dict:
    """
    Giống Reputa-Demo1: Facebook → BrowserConfig + scroll (sys.argv is_fb=1); site khác → AsyncWebCrawler() mặc định (is_fb=0).
    Tham số facebook_force_enhanced giữ tương thích API, không còn nhánh 'simple' cho FB (tránh markdown rỗng / crawl fail).
    """
    python_path = _resolve_crawl4ai_python()
    demo1_style = getattr(settings, "FACEBOOK_CRAWL_DEMO1_STYLE", True)
    fetch_url, is_fb = normalize_facebook_crawl_url(url)
    if is_fb and not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        raise Crawl4aiError(
            "Facebook browser crawl (Crawl4AI/Chromium) đang tắt (REPUTA_FACEBOOK_BROWSER_CRAWL=false). "
            "Dùng mbasic + FACEBOOK_COOKIE, Graph API, hoặc bật cờ trong .env nếu bạn chấp nhận chạy Chromium."
        )
    if is_fb:
        fetch_url = unwrap_facebook_tracking_url(fetch_url)
        # URL bài viết cần ưu tiên chế độ "enhanced" để mở rộng luồng bình luận.
        if facebook_force_enhanced or _is_facebook_post_like_url(fetch_url):
            demo1_style = False
        timeout = max(int(timeout), 300 if demo1_style else 480)
    else:
        low_u = (fetch_url or "").lower()
        if "instagram.com" in low_u or "tiktok.com" in low_u:
            timeout = max(int(timeout), 200)

    script = _CRAWL4AI_SCRIPT

    try:
        env = os.environ.copy()
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("RICH_DISABLE", "1")
        env.setdefault("CRAWL4AI_LOG_LEVEL", "ERROR")
        fb_store = _resolve_fb_storage_for_crawl()
        if fb_store:
            env["REPUTA_FB_STORAGE"] = fb_store
        fb_scroll = int(getattr(settings, "FACEBOOK_CRAWL_MAX_SCROLL_STEPS", 55))
        if facebook_scroll_steps is not None:
            fb_scroll = int(facebook_scroll_steps)
        env["REPUTA_FB_SCROLL_STEPS"] = str(
            max(12, min(fb_scroll, 120 if demo1_style else 350))
        )
        env["REPUTA_FB_DEMO1_STYLE"] = "true" if demo1_style else "false"
        if getattr(settings, "FACEBOOK_UNLIMITED_SCROLL", True):
            env["REPUTA_FB_UNLIMITED_SCROLL"] = "true"
        else:
            env["REPUTA_FB_UNLIMITED_SCROLL"] = "false"
        if not getattr(settings, "FACEBOOK_CRAWL_EXPAND_JS", True):
            env["REPUTA_FB_NO_EXPAND_JS"] = "true"
        fb_cookie = settings.FACEBOOK_COOKIE.strip()
        if fb_cookie:
            env["FACEBOOK_COOKIE"] = fb_cookie

        ua_soc = int(getattr(settings, "URL_ANALYZER_SOCIAL_MAX_SCROLL_STEPS", 72))
        pm_soc = int(getattr(settings, "PAGE_MONITOR_SOCIAL_MAX_SCROLL_STEPS", 96))
        social_scroll = max(ua_soc, pm_soc)
        env["REPUTA_SOCIAL_SCROLL_STEPS"] = str(max(24, min(social_scroll, 165)))

        crawl_mode = _crawl_argv_mode(fetch_url, is_fb)
        argv = [python_path, "-u", "-c", script, fetch_url, crawl_mode]
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=False,
            timeout=timeout,
            cwd=str(Path(python_path).resolve().parent),
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise Crawl4aiError(f"Crawl4AI timeout: {exc}") from exc
    except Exception as exc:
        raise Crawl4aiError(f"Crawl4AI error: {exc}") from exc

    stdout_text = (completed.stdout or b"").decode("utf-8", errors="ignore")
    stderr = (completed.stderr or b"").decode("utf-8", errors="ignore").strip()
    if completed.returncode != 0:
        raise Crawl4aiError(f"Crawl4AI failed: {stderr or 'unknown error'}")

    raw = stdout_text.strip()
    if not raw:
        raise Crawl4aiError(f"Crawl4AI không trả về dữ liệu. {stderr}".strip())

    last_line = ""
    for line in raw.splitlines():
        if line.strip():
            last_line = line.strip()
    if not last_line:
        raise Crawl4aiError(f"Crawl4AI không trả về JSON. {stderr}".strip())

    try:
        data = json.loads(last_line)
    except json.JSONDecodeError as exc:
        raise Crawl4aiError(f"Không parse được JSON: {exc}. Raw: {last_line[:200]}") from exc

    if is_fb:
        data = _apply_facebook_crawl_fallback(data, fetch_url)
        md = (data.get("markdown") or "").strip()
        rh = (data.get("raw_html") or "").strip()
        links = _extract_fb_post_links(md, rh, fetch_url=fetch_url)
        if links:
            data["fb_post_links"] = links
        imgs = _extract_fb_image_urls(md, rh)
        if imgs:
            data["image_urls"] = imgs

    return data


# ---------------------------------------------------------------------------
# Facebook crawling — cookie-based authenticated fetch via mbasic.facebook.com
# ---------------------------------------------------------------------------

_LOGIN_WALL_SIGNALS = [
    "đăng nhập", "tạo tài khoản", "log in", "create account",
    "forgotten account", "quên tài khoản", "sign up", "đăng ký",
    "sử dụng ứng dụng facebook", "mở ứng dụng", "trình duyệt được hỗ trợ",
    "trình duyệt này không được hỗ trợ", "trình duyệt này không hỗ trợ",
    "use the facebook app", "open app", "supported browser",
    "this browser is not supported", "unsupported-interstitial",
    "explore the things you love", "email address or mobile number",
    "nhấn để sử dụng trình duyệt", "tải facebook lite",
    "download facebook lite",
]

_FB_POST_MARKERS = (
    "/posts/",
    "story_fbid=",
    "/permalink/",
    "/videos/",
    "/reel/",
    "watch/?v=",
    "watch?v=",
)


def _fb_rewrite_url(url: str, variant: str = "mbasic") -> str:
    return re.sub(
        r'https?://(www\.|web\.|m\.|mbasic\.)?facebook\.com',
        f'https://{variant}.facebook.com',
        url,
    )


def _extract_fb_title(html: str) -> str:
    m = re.search(r'<title[^>]*>([^<]+)</title>', html, re.I)
    if m:
        title = m.group(1).strip()
        title = re.sub(r'\s*[\|–-]\s*Facebook$', '', title)
        return title
    return ""


def _html_to_text(html: str) -> str:
    import html as html_mod
    text = re.sub(r'<script[^>]*>.*?</script>', ' ', html, flags=re.S | re.I)
    text = re.sub(r'<style[^>]*>.*?</style>', ' ', text, flags=re.S | re.I)
    text = re.sub(r'<[^>]+>', '\n', text)
    text = html_mod.unescape(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return '\n'.join(lines)


def _normalize_fb_candidate_url(url: str) -> str:
    raw = (url or "").strip().replace("&amp;", "&")
    raw = raw.replace("\\/", "/").replace("\\u0025", "%").replace("\\", "")
    if not raw:
        return ""
    raw = raw.strip('\'"()[]<> \t\r\n')
    if raw.startswith("//"):
        raw = "https:" + raw
    if raw.startswith("/"):
        raw = "https://www.facebook.com" + raw
    low = raw.lower()
    if "facebook.com" not in low and "fb.com" not in low:
        return ""
    raw = unwrap_facebook_tracking_url(raw)
    raw = re.sub(
        r'https?://(www\.|web\.|m\.|mbasic\.)?(facebook\.com|fb\.com)',
        r'https://www.facebook.com',
        raw,
        flags=re.I,
    )
    return raw


def _looks_like_fb_post_url(url: str) -> bool:
    low = (url or "").lower()
    if "facebook.com" not in low:
        return False
    # Allow /share/* as candidate; it will be expanded to canonical post URL later.
    if "/share/" in low:
        return True
    if "comment_id=" in low or "/comment/" in low or "/comments/" in low:
        return False
    return any(marker in low for marker in _FB_POST_MARKERS)


_FB_PATH_RESERVED = frozenset(
    {
        "watch",
        "marketplace",
        "gaming",
        "ads",
        "l.php",
        "login",
        "reg",
        "share",
        "sharer",
        "events",
        "reel",
        "reels",
        "stories",
        "messages",
        "notifications",
        "settings",
        "help",
        "policies",
    }
)


def _fb_scope_path_prefix(fetch_url: str) -> str | None:
    """Prefix như /tenfanpage/ hoặc /groups/123/ để lọc link bài cùng nguồn, bớt link sidebar."""
    raw = (fetch_url or "").strip()
    if not raw:
        return None
    try:
        p = urlparse(unwrap_facebook_tracking_url(raw))
        if (p.path or "").lower().startswith("/profile.php"):
            qs = parse_qs(p.query)
            uid = (qs.get("id") or [""])[0].strip()
            if uid.isdigit():
                return f"/profile.php?id={uid}".lower()
            return None
        parts = [seg for seg in (p.path or "").split("/") if seg]
        if not parts:
            return None
        if parts[0].lower() == "groups" and len(parts) >= 2:
            return f"/groups/{parts[1]}/".lower()
        if parts[0].lower() == "pages" and len(parts) >= 2:
            return f"/pages/{parts[1]}/".lower()
        if parts[0].lower() in _FB_PATH_RESERVED:
            return None
        return f"/{parts[0]}/".lower()
    except Exception:
        return None


def _fb_story_ids_from_url(url: str) -> set[str]:
    out: set[str] = set()
    raw = (url or "").strip()
    if not raw:
        return out
    try:
        qs = parse_qs(urlparse(raw).query)
        for key in ("story_fbid", "fbid", "id"):
            vals = qs.get(key) or []
            for v in vals:
                v = (v or "").strip()
                if v.isdigit() and len(v) >= 8:
                    out.add(v)
    except Exception:
        pass
    return out


def _fb_post_link_matches_fetch_context(fetch_url: str, candidate_norm: str) -> bool:
    """Chỉ giữ permalink cùng bài (pfbid/story_fbid) hoặc cùng fanpage/group với URL đang crawl."""
    fu = (fetch_url or "").strip()
    if not fu:
        return True
    low_c = (candidate_norm or "").lower()
    if not low_c:
        return False
    for token in re.findall(r"pfbid[a-z0-9_-]+", fu, flags=re.I):
        if token.lower() in low_c:
            return True
    ids = _fb_story_ids_from_url(fu)
    if ids:
        return any(i in low_c for i in ids)
    scope = _fb_scope_path_prefix(fu)
    if scope:
        return scope in low_c
    return True


def _extract_fb_post_links(markdown: str, raw_html: str, *, fetch_url: str = "") -> list[str]:
    seen: set[str] = set()
    out: list[str] = []

    def push(cand: str) -> None:
        norm = _normalize_fb_candidate_url(cand)
        if not norm:
            return
        if not _looks_like_fb_post_url(norm):
            return
        if not _fb_post_link_matches_fetch_context(fetch_url, norm):
            return
        if norm in seen:
            return
        seen.add(norm)
        out.append(norm)

    for source in (markdown or "", raw_html or ""):
        if not source:
            continue
        for m in re.finditer(r'https?://(?:www\.|web\.|m\.|mbasic\.)?(?:facebook\.com|fb\.com)/[^\s"\'<>)]+', source, re.I):
            push(m.group(0))
        for m in re.finditer(r'href=["\']([^"\']+)["\']', source, re.I):
            push(m.group(1))
        for m in re.finditer(r'https:\\/\\/(?:www\\.|web\\.|m\\.|mbasic\\.)?(?:facebook\\.com|fb\\.com)\\/[^"\\]+', source, re.I):
            push(m.group(0).replace("\\/", "/"))

    push(fetch_url)
    return out[:40]


def _extract_fb_image_urls(markdown: str, raw_html: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []

    def push(cand: str) -> None:
        u = (cand or "").strip().replace("&amp;", "&").strip('\'"()[]<>')
        if not u:
            return
        if u.startswith("//"):
            u = "https:" + u
        low = u.lower()
        if not low.startswith("http"):
            return
        if ("scontent" not in low and "fbcdn.net" not in low and "fbsbx.com" not in low):
            return
        if not re.search(r'\.(?:jpg|jpeg|png|webp)(?:[?#]|$)', low):
            return
        if any(x in low for x in ("profile", "emoji", "safe_image.php", "static.xx.fbcdn.net")):
            return
        if u in seen:
            return
        seen.add(u)
        out.append(u)

    for source in (raw_html or "", markdown or ""):
        if not source:
            continue
        for m in re.finditer(r'https?://[^\s"\'<>)]+', source, re.I):
            push(m.group(0))
        for m in re.finditer(r'https:\\/\\/[^\s"\'<>]+', source, re.I):
            push(m.group(0).replace("\\/", "/"))

    return out[:30]


def _is_login_wall(html: str) -> bool:
    lower = html.lower()
    if 'unsupported-interstitial' in lower:
        return True
    hits = sum(1 for sig in _LOGIN_WALL_SIGNALS if sig in lower)
    return hits >= 2


def _fb_fallback_text_from_http(url: str) -> tuple[str, str, str]:
    """
    Lấy văn bản/HTML qua requests (có cookie nếu cấu hình) khi Crawl4AI thiếu HTML / markdown.
    Trả (text, title_guess, raw_html_truncated).
    """
    u = unwrap_facebook_tracking_url((url or "").strip())
    if not u.startswith("http"):
        return "", "", ""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,*/*",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }
    ck = (settings.FACEBOOK_COOKIE or "").strip()
    if ck:
        headers["Cookie"] = ck
    try:
        r = requests.get(u, headers=headers, timeout=28, allow_redirects=True)
        html = r.text or ""
        if len(html) < 400:
            return "", "", ""
        if _is_login_wall(html):
            return "", "", ""
        title = _extract_fb_title(html)
        text = _html_to_text(html)
        html_keep = html[:900_000] if len(html) > 900_000 else html
        if len(text.strip()) < 60:
            return "", "", html_keep
        return text, title, html_keep
    except Exception as exc:
        logger.info("_fb_fallback_text_from_http: %s", exc)
        return "", "", ""


def _apply_facebook_crawl_fallback(data: dict, fetch_url: str) -> dict:
    """
    Bổ sung raw_html cho parser bình luận; KHÔNG ghi đè markdown có dạng [Tên](url) (parser Demo1).
    """
    if not isinstance(data, dict):
        return data
    md = (data.get("markdown") or "").strip()
    rh0 = (data.get("raw_html") or "").strip()
    base = unwrap_facebook_tracking_url(fetch_url)
    has_comment_links = "[" in md and "](" in md and "facebook.com" in md.lower()

    text, title, html_got = "", "", ""
    need_html = len(rh0) < 800
    need_body = len(md) < 40 and not has_comment_links

    if need_html or need_body:
        text, title, html_got = _fb_fallback_text_from_http(base)
        if len(html_got) < 800:
            for variant in ("mbasic", "m"):
                t2, tit2, h2 = _fb_fallback_text_from_http(_fb_rewrite_url(base, variant))
                if len(h2) > len(html_got):
                    text, title, html_got = t2, tit2 or title, h2
                if len(html_got) >= 800 and len((t2 or "").strip()) >= 60:
                    break

    out = dict(data)
    if len(html_got) > len(rh0):
        out["raw_html"] = html_got
        logger.info("FB fallback: bổ sung raw_html (%s chars)", len(html_got))
    if title and not (out.get("title") or "").strip():
        out["title"] = title

    if need_body and len((text or "").strip()) >= 60 and not has_comment_links:
        out["markdown"] = text
        logger.info("FB fallback: điền markdown từ HTTP (plain) vì Crawl4AI quá ngắn")
    elif has_comment_links and len(md) < 120:
        logger.info("FB: giữ markdown gốc (có link) để parser bình luận")

    return out


def crawl_facebook_mobile(url: str, timeout: int = 25) -> dict:
    """
    Fetch Facebook via mbasic.facebook.com with cookie authentication.
    This is the ONLY reliable way to get Facebook comments without Graph API.

    Requires FACEBOOK_COOKIE in .env (copy from browser DevTools).
    """
    fb_cookie = settings.FACEBOOK_COOKIE.strip()
    if not fb_cookie:
        logger.warning(
            "FACEBOOK_COOKIE not set — Facebook comment extraction will fail. "
            "Set it in backend/.env (copy your cookie from browser DevTools)."
        )

    html = ""
    is_wall = True

    for variant in ("mbasic", "m"):
        try:
            fb_url = _fb_rewrite_url(url, variant)
            headers = {
                "User-Agent": _MOBILE_UA,
                "Accept": "text/html,application/xhtml+xml,*/*",
                "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
            }
            if fb_cookie:
                headers["Cookie"] = fb_cookie

            # Disable auto-redirects to avoid intent:// / fb:// deep links
            resp = requests.get(
                fb_url, headers=headers, timeout=timeout, allow_redirects=False,
            )
            hops = 5
            while resp.is_redirect and hops > 0:
                loc = resp.headers.get("Location", "")
                if not loc.startswith("http"):
                    logger.info(f"Facebook {variant} redirected to non-HTTP: {loc[:100]}")
                    resp = None
                    break
                resp = requests.get(loc, headers=headers, timeout=timeout, allow_redirects=False)
                hops -= 1
            if resp is None:
                continue
            resp.raise_for_status()
            html = resp.text

            if html and len(html) > 500:
                is_wall = _is_login_wall(html)
                if not is_wall:
                    logger.info(f"Facebook {variant} succeeded with auth (no login wall)")
                    break
                logger.info(f"Facebook {variant} returned login wall")
        except Exception as e:
            logger.info(f"Facebook {variant} failed: {e}")
            continue

    if not html or len(html) < 200:
        raise Crawl4aiError("Facebook fetch failed: trang rỗng hoặc bị chặn.")

    title = _extract_fb_title(html)
    text_content = _html_to_text(html)

    # Detect SPA shell: large HTML but almost no text content
    if not is_wall and len(html) > 5000 and len(text_content) < 300:
        logger.info("Facebook returned SPA shell (large HTML, tiny text) — marking as login wall")
        is_wall = True

    return {
        "url": url,
        "title": title or "Facebook Post",
        "markdown": text_content,
        "raw_html": html,
        "is_login_wall": is_wall,
    }
