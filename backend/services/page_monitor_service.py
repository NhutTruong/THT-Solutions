"""
Page Monitor Service — core logic for monitoring Facebook Pages, Groups, and Shops.

Workflow:
  1. User adds a page URL -> normalize, detect type; Facebook/IG/TikTok: seed demo (không crawl thật mặc định)
  2. Scheduler: FB/IG/TikTok chỉ giữ/tạo demo; YouTube/Reddit dùng API như cấu hình
  3. For each post: crawl content + comments, run sentiment analysis
  4. Aggregate stats and trigger alerts when needed
"""
import hashlib
import json as _alert_json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import parse_qs, urlencode, unquote, urlparse, urljoin

import requests
from requests.exceptions import Timeout as RequestsTimeout
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy import or_, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.config import settings
from backend.models import MonitoredPage, MonitoredPost, PageComment, Notification, Alert
from backend.utils.ai_service import analyze_sentiment
from backend.services.ml_service import ml_service
from backend.services.comment_service import (
    crawl_facebook_comments,
    crawl_facebook_comments_from_html,
    crawl_facebook_comments_via_playwright,
    merge_facebook_comment_lists,
    is_invalid_fb_comment_text,
    comment_resembles_post_body,
)
from backend.utils.crawl4ai_runner import (
    crawl4ai_url,
    Crawl4aiError,
    crawl_facebook_mobile,
    expand_facebook_share_url,
    unwrap_facebook_tracking_url,
)
from backend.utils.text_processing import clean_facebook_article_text
from backend.services.social_adapter_service import (
    detect_social_platform,
    extract_social_comments_from_markdown,
    extract_social_content_preview,
    extract_social_posts_from_crawl,
    finalize_social_post_dict,
)
from backend.services.youtube_service import (
    extract_video_id,
    get_video_comments,
    get_video_details,
    is_youtube_channel_url,
    is_youtube_configured,
    list_uploaded_video_ids,
    normalize_youtube_video_watch_url,
    resolve_youtube_channel,
)
from backend.services.reddit_service import (
    extract_subreddit_name,
    fetch_post_comments_flat,
    fetch_subreddit_posts,
    is_reddit_configured,
    is_reddit_subreddit_url,
    normalize_reddit_sub_url,
)
from backend.services.ai_insight_service import score_content_risk, suggested_actions_for_risk

logger = logging.getLogger("page_monitor")


def should_seed_social_demo(platform: str) -> bool:
    """FB / IG / TikTok trên Page Monitor: luôn seed demo khi thêm nguồn (không crawl thật mặc định)."""
    return platform in {"facebook", "instagram", "tiktok"}


def _page_monitor_social_demo_only() -> bool:
    """Khi True: quét scheduler không gọi crawl Facebook/IG/TikTok — chỉ dữ liệu minh họa."""
    return getattr(settings, "REPUTA_PAGE_MONITOR_SOCIAL_DEMO_ONLY", True)


def _page_monitor_facebook_enabled() -> bool:
    """Kill-switch: khi False, Page Monitor bỏ qua hoàn toàn crawl Facebook."""
    return bool(getattr(settings, "REPUTA_PAGE_MONITOR_FACEBOOK_ENABLED", False))


def _social_demo_only_monitor_scan(db: Session, page: MonitoredPage, page_id: int) -> list[MonitoredPost]:
    """
    Luồng Page Monitor cho mạng xã hội (demo): seed nếu trống, không bao giờ chạy crawl HTML/Graph.
    """
    from backend.services.social_demo_seed import seed_demo_for_page

    pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if not pg:
        return []
    cnt = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id).count()
    if cnt == 0:
        try:
            seed_demo_for_page(db, pg)
            db.commit()
            db.refresh(pg)
        except Exception as exc:
            logger.warning("social_demo_only seed failed page_id=%s: %s", page_id, exc)
            try:
                db.rollback()
            except Exception:
                pass
            pg2 = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if pg2:
                _set_page_scan_state(
                    db,
                    pg2,
                    "failed",
                    f"Không tạo được dữ liệu demo: {exc}"[:900],
                    finished=True,
                    commit=True,
                )
        return []

    cnt2 = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id).count()
    pg3 = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if pg3:
        _set_page_scan_state(
            db,
            pg3,
            "success",
            "Dữ liệu minh họa (demo): không crawl thật từ Facebook/Instagram/TikTok — dùng để xem thử sản phẩm.",
            found_count=cnt2,
            finished=True,
            commit=True,
        )
    return []


# Old feature-phone UA that mbasic.facebook.com was designed for.
# Modern Chrome Mobile UAs trigger the "unsupported browser" interstitial.
_MBASIC_UA = (
    "Mozilla/5.0 (Linux; U; Android 4.3; en-us; SM-N900T) "
    "AppleWebKit/534.30 (KHTML, like Gecko) Version/4.0 Mobile Safari/534.30"
)
# Separate UA for m.facebook.com (accepts newer UAs)
_MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 10; SM-A205U) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/96.0.4664.104 Mobile Safari/537.36"
)

_LOGIN_WALL_SIGNALS = [
    "tạo tài khoản mới", "create new account",
    "đăng nhập facebook", "log in to facebook",
    "quên mật khẩu", "forgotten password",
    "sử dụng ứng dụng facebook", "use the facebook app",
    "trình duyệt được hỗ trợ", "unsupported browser",
    "unsupported-interstitial",
    "trình duyệt này không hỗ trợ",
    "tải facebook lite", "download facebook lite",
]

_FB_DISPLAY_NOISE_EXACT = {
    "thích",
    "bình luận",
    "chia sẻ",
    "trả lời",
    "reply",
    "like",
    "share",
    "comment",
    "tác giả",
    "công khai",
    "public",
    "xem thêm",
    "xem thêm trên facebook",
    "see more on facebook",
    "xem thêm bình luận",
    "view more comments",
    "viết bình luận",
    "write a comment",
    "tài khoản đã xác minh",
}

_FB_DISPLAY_NOISE_CONTAINS = (
    "xem thêm bình luận",
    "view more comments",
    "see more on facebook",
    "xem thêm trên facebook",
    "đăng nhập",
    "create new account",
    "log in to facebook",
    "email hoặc số điện thoại",
    "email or phone",
    "mật khẩu",
    "tài khoản đã xác minh",
    "đã chia sẻ với công khai",
    "đã chia sẻ công khai",
    "facebook.com",
)

_SENTIMENT_MODEL_KEY = "phobert"


def _target_post_count() -> int:
    return max(5, min(50, int(getattr(settings, "PAGE_MONITOR_TARGET_POSTS", 50) or 50)))


def _target_comment_count() -> int:
    """Giới hạn 5–10 BL/bài cho giám sát (đủ phân tích, tránh crawl quá sâu)."""
    n = int(getattr(settings, "PAGE_MONITOR_TARGET_COMMENTS", 10) or 10)
    return max(5, min(10, n))


def _youtube_monitor_comment_target() -> int:
    """Mục tiêu BL/video khi quét kênh YouTube (50–500), tách khỏi PAGE_MONITOR_TARGET_COMMENTS."""
    n = int(getattr(settings, "YOUTUBE_MONITOR_TARGET_COMMENTS", 100) or 100)
    return max(50, min(500, n))


def _youtube_comment_order() -> str:
    raw = (getattr(settings, "YOUTUBE_COMMENT_ORDER", "relevance") or "relevance").strip().lower()
    return raw if raw in ("relevance", "time") else "relevance"


def _youtube_inline_emotion_limit() -> int:
    n = int(getattr(settings, "YOUTUBE_COMMENT_INLINE_EMOTION_LIMIT", 80) or 80)
    return max(10, min(400, n))


def build_youtube_owner_insight(
    texts: list[str],
    *,
    positive: int,
    negative: int,
    neutral: int,
) -> dict[str, Any]:
    """
    Insight đơn giản cho chủ kênh (rule-based): từ khóa lặp, % cảm xúc, khuyến nghị ngắn.
    """
    total = max(1, positive + negative + neutral)
    vi_stop = {
        "và", "của", "cho", "với", "là", "có", "không", "đã", "một", "những", "này", "được",
        "trên", "trong", "thì", "để", "nếu", "sẽ", "tôi", "bạn", "video", "hay", "quá",
        "the", "a", "an", "is", "it", "to", "of", "and", "or", "in", "for",
    }
    freq: dict[str, int] = {}
    for t in texts:
        low = (t or "").lower()
        for w in re.split(r"[^\wÀ-ỹ]+", low):
            if len(w) < 3 or w in vi_stop:
                continue
            freq[w] = freq.get(w, 0) + 1
    top_kw = sorted(freq.keys(), key=lambda k: (-freq[k], k))[:12]

    neg_pct = round(negative / total * 100, 1)
    pos_pct = round(positive / total * 100, 1)
    neu_pct = round(100.0 - neg_pct - pos_pct, 1)

    recs: list[str] = []
    if neg_pct >= 35:
        recs.append(
            "Tỷ lệ tiêu cực cao: ưu tiên trả lời vài bình luận mang tính phản biện để tránh lan truyền hiểu nhầm."
        )
    elif neg_pct >= 18:
        recs.append("Theo dõi cụm bình luận tiêu cực có nhiều thích — có thể là điểm nóng cần làm rõ trong video tiếp theo.")
    if pos_pct >= 55:
        recs.append("Động lực tích cực tốt: có thể ghim/thả tim các ý kiến đồng thuận để củng cố cộng đồng.")
    if top_kw:
        recs.append(f"Chủ đề lặp trong BL: {', '.join(top_kw[:5])} — gợi ý nhắc lại hoặc làm FAQ ngắn.")
    if len(texts) >= 40 and neu_pct >= 50:
        recs.append("Nhiều BL trung lập/hỏi thông tin: cân nhắc mô tả hoặc ghim bình luận chốt ý chính.")
    recs = recs[:5]
    if not recs:
        recs = ["Tiếp tục quét định kỳ để theo dõi xu hướng bình luận theo thời gian."]

    return {
        "top_keywords": top_kw[:8],
        "positive_pct": pos_pct,
        "negative_pct": neg_pct,
        "neutral_pct": neu_pct,
        "recommendations": recs,
    }


def _replace_post_comments_from_youtube_rows(
    db: Session,
    post: MonitoredPost,
    raw_rows: list[dict[str, Any]],
    *,
    body: str,
    title: str,
    details: dict[str, Any],
) -> None:
    """Xóa BL cũ, ghi mẫu hiển thị từ YouTube; sentiment tổng tính trên toàn bộ tập đã quét."""
    def _dedupe_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for r in rows:
            cid = str(r.get("youtube_comment_id") or "").strip()
            txt = (r.get("comment_text") or "").strip().lower()
            key = cid or _comment_identity_hash(txt[:512], str(r.get("username") or ""))
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(r)
        return out

    def _pick_display_sample(rows: list[dict[str, Any]], sample_size: int = 100) -> list[dict[str, Any]]:
        if len(rows) <= sample_size:
            return rows
        def _created_ts(v: Any) -> float:
            try:
                if isinstance(v, datetime):
                    return float(v.timestamp())
            except Exception:
                return 0.0
            return 0.0
        groups = {"positive": [], "neutral": [], "negative": []}
        for r in rows:
            lab = str(r.get("sentiment") or "neutral").lower()
            if lab not in groups:
                lab = "neutral"
            groups[lab].append(r)
        for k in groups:
            groups[k].sort(
                key=lambda x: (
                    int(x.get("like_count") or 0) + 2 * int(x.get("reply_count") or 0),
                    _created_ts(x.get("created_at")),
                ),
                reverse=True,
            )

        total = max(1, len(rows))
        target = {
            "positive": max(10, min(45, round(sample_size * (len(groups["positive"]) / total)))),
            "neutral": max(10, min(45, round(sample_size * (len(groups["neutral"]) / total)))),
            "negative": max(10, min(45, round(sample_size * (len(groups["negative"]) / total)))),
        }
        picked: list[dict[str, Any]] = []
        seen2: set[str] = set()
        for lab in ("negative", "neutral", "positive"):
            for r in groups[lab][: target[lab]]:
                cid = str(r.get("youtube_comment_id") or "")
                if cid in seen2:
                    continue
                seen2.add(cid)
                picked.append(r)
        if len(picked) < sample_size:
            rest = sorted(
                rows,
                key=lambda x: (
                    int(x.get("like_count") or 0) + 2 * int(x.get("reply_count") or 0),
                    _created_ts(x.get("created_at")),
                ),
                reverse=True,
            )
            for r in rest:
                if len(picked) >= sample_size:
                    break
                cid = str(r.get("youtube_comment_id") or "")
                if cid in seen2:
                    continue
                seen2.add(cid)
                picked.append(r)
        return picked[:sample_size]

    full_rows = _dedupe_rows(raw_rows or [])
    db.query(PageComment).filter(PageComment.post_id == post.id).delete(synchronize_session=False)
    pos = neg = neu = 0
    content_for_cmp = (post.content_text or "").strip()
    emotion_cap = _youtube_inline_emotion_limit()
    for rc in full_rows:
        label = (rc.get("sentiment") or "neutral").strip().lower()
        if label not in ("positive", "negative", "neutral"):
            label = "neutral"
        if label == "positive":
            pos += 1
        elif label == "negative":
            neg += 1
        else:
            neu += 1

    display_rows = _pick_display_sample(full_rows, sample_size=100)
    for idx, rc in enumerate(display_rows):
        c_text = (rc.get("comment_text") or "").strip()
        if rc.get("is_reply"):
            c_text = f"↳ {c_text}"
        if len(c_text) < 2:
            continue
        if content_for_cmp and comment_resembles_post_body(c_text, content_for_cmp):
            continue
        uname = (rc.get("username") or "").strip()
        c_hash = _comment_identity_hash(c_text, uname)
        label = (rc.get("sentiment") or "neutral").strip().lower()
        if label not in ("positive", "negative", "neutral"):
            label = "neutral"
        if idx < emotion_cap and c_text:
            c_em = ml_service.detect_emotion(c_text[:512])
        else:
            c_em = {}
        db.add(
            PageComment(
                post_id=post.id,
                comment_text=c_text[:2000],
                username=uname[:255] or "YouTube",
                like_count=max(0, int(rc.get("like_count") or 0)),
                reply_count=max(0, int(rc.get("reply_count") or 0)),
                sentiment=label,
                sentiment_score=float(rc.get("sentiment_score") or 0.5),
                emotion_label=c_em.get("label"),
                comment_hash=c_hash,
                created_at=rc.get("created_at"),
            )
        )

    post.total_comments = pos + neg + neu
    post.positive_count = pos
    post.negative_count = neg
    post.neutral_count = neu
    post.ai_summary = _build_comment_trend_summary(pos, neg, neu)
    post.last_comment_scan_at = datetime.utcnow()
    total = max(1, post.total_comments)
    neg_ratio = neg / total
    risk = score_content_risk(
        sentiment=post.sentiment,
        negative_ratio=neg_ratio,
        comment_count=post.total_comments,
        reaction_count=int(details.get("like_count") or 0),
        share_count=0,
        text=body or title or "",
    )
    post.risk_score = risk["score"]
    post.risk_level = risk["level"]
    if risk.get("reasons"):
        post.ai_summary = f"{post.ai_summary} Lý do rủi ro: {'; '.join(risk['reasons'][:2])}."
    post.ai_summary = (
        f"{post.ai_summary} Coverage sentiment: full={len(full_rows)}; display_sample={len(display_rows)}."
    )[:1800]


def _max_saved_posts_per_source() -> int:
    return max(10, min(50, int(getattr(settings, "PAGE_MONITOR_MAX_STORED_POSTS", 50) or 50)))


def _remaining_budget_seconds(scan_deadline: float | None, default_seconds: int) -> int:
    if scan_deadline is None:
        return max(20, int(default_seconds))
    return max(10, int(scan_deadline - time.monotonic()))


def _social_post_item_has_signal(
    content: str,
    media: list | None,
    post_url: str,
    profile_url: str,
    platform: str,
) -> bool:
    """Reject profile-only noise: need caption, media, or a distinct post/video URL."""
    pu = (post_url or "").strip().rstrip("/")
    prof = (profile_url or "").strip().rstrip("/")
    if pu and prof and pu.lower() == prof.lower():
        return False
    if len((content or "").strip()) >= 12:
        return True
    if media and len(media) > 0:
        return True
    low = pu.lower()
    if platform == "instagram" and any(x in low for x in ("/p/", "/reel/", "/reels/", "/tv/")):
        return True
    if platform == "tiktok" and "/video/" in low:
        return True
    if platform == "tiktok" and "/@" in low and "/video/" not in low and len((content or "").strip()) < 8:
        return False
    return len(pu) > len(prof) + 12


def _default_monitor_interval_minutes() -> int:
    return max(2, min(30, int(getattr(settings, "PAGE_MONITOR_DEFAULT_INTERVAL_MINUTES", 3) or 3)))


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------

def _normalize_fb_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url.lstrip("/")
    url = re.sub(r'https?://(www\.|web\.|m\.|mbasic\.)?facebook\.com',
                 'https://www.facebook.com', url)
    # fb.com / fb.me — cùng host Meta, chuẩn hóa để trùng URL và nhận slug đúng
    url = re.sub(r'https?://(www\.)?fb\.com(?=/|$)', 'https://www.facebook.com', url, flags=re.I)
    url = re.sub(r'https?://(www\.)?fb\.me(?=/|$)', 'https://www.facebook.com', url, flags=re.I)
    url = url.rstrip('/')
    return url


def _normalize_social_url(url: str) -> str:
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url.lstrip("/")
    return url.rstrip("/")


def _detect_monitor_platform(url: str) -> str:
    platform = detect_social_platform(url)
    if platform in {"instagram", "tiktok", "youtube", "reddit"}:
        return platform
    return "facebook"


def _extract_public_social_slug(url: str) -> str:
    parsed = urlparse(_normalize_social_url(url))
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").strip("/")
    parts = [p for p in path.split("/") if p]
    if not parts:
        return ""
    if "instagram.com" in host:
        blocked = {"p", "reel", "reels", "stories", "explore", "accounts"}
        return "" if parts[0].lower() in blocked else parts[0]
    if "tiktok.com" in host:
        if parts[0].startswith("@"):
            return parts[0]
        blocked = {"video", "tag", "music", "discover", "login"}
        return "" if parts[0].lower() in blocked else parts[0]
    return ""


def _extract_youtube_channel_slug(url: str) -> str:
    """Khóa nhận diện nguồn YouTube (kênh) cho add_page — không gọi API."""
    if not is_youtube_channel_url(url):
        return ""
    raw = (url or "").strip()
    if not raw.startswith("http"):
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    path = (parsed.path or "").strip("/")
    parts = [p for p in path.split("/") if p]
    if not parts:
        return "youtube"
    low0 = parts[0].lower()
    if low0 == "channel" and len(parts) >= 2:
        return f"channel/{parts[1]}"
    if low0 == "user" and len(parts) >= 2:
        return f"user/{parts[1]}"
    if low0 == "c" and len(parts) >= 2:
        return f"c/{parts[1]}"
    if parts[0].startswith("@"):
        return parts[0]
    return parts[0]


def _extract_page_slug(url: str) -> str:
    """Extract the page/group slug from any Facebook URL format."""
    normalized = _normalize_fb_url(url)
    parsed = urlparse(normalized)
    path = parsed.path.strip('/')
    query = parsed.query

    if not path and not query:
        return ""

    parts = path.split('/')

    # /groups/GroupName or /groups/123456
    if parts[0] == "groups" and len(parts) >= 2:
        return f"groups/{parts[1]}"

    # /profile.php?id=100064123456
    if parts[0] == "profile.php":
        m = re.search(r'id=(\d+)', query or "")
        if m:
            return f"profile.php?id={m.group(1)}"
        return ""

    # /share/p/... - this is a POST link, not a page
    if parts[0] == "share":
        return ""

    # /pages/category/PageName/123456
    if parts[0] == "pages" and len(parts) >= 3:
        return parts[2]

    # /p/PageName - another page format
    if parts[0] == "p" and len(parts) >= 2:
        return parts[1]

    # /PageName or /PageName/posts/... etc
    slug = parts[0]
    # Filter out non-page paths
    non_page_paths = {
        "watch", "reel", "reels", "stories", "story", "events",
        "marketplace", "gaming", "search", "photo", "photo.php",
        "hashtag", "help", "settings", "notifications",
    }
    if slug.lower() in non_page_paths:
        return ""

    return slug


def _to_mbasic_url(page_slug: str) -> str:
    if page_slug.startswith("profile.php"):
        return f"https://mbasic.facebook.com/{page_slug}"
    return f"https://mbasic.facebook.com/{page_slug}"


def _detect_page_type(url: str) -> str:
    lower = url.lower()
    if "/groups/" in lower:
        return "group"
    if "marketplace" in lower or "shop" in lower or "commerce" in lower:
        return "shop"
    return "fanpage"


def _canonical_fb_story_key(url: str) -> str:
    """
    Khóa ổn định cho cùng một bài — tránh trùng khi URL khác dạng (mbasic/www, query thừa).
    """
    if not url:
        return ""
    u = unquote(url.strip().replace("&amp;", "&"))
    m = re.search(r"(?:[?&])story_fbid=(\d+)", u)
    if m:
        return f"sf_{m.group(1)}"
    m = re.search(r"/videos/(\d+)", u)
    if m:
        return f"v_{m.group(1)}"
    m = re.search(r"[?&]v=(\d+)", u)
    if "/video" in u.lower() and m:
        return f"v_{m.group(1)}"
    m = re.search(r"(pfbid[A-Za-z0-9_-]{16,})", u)
    if m:
        return m.group(1)[:120]
    m = re.search(r"/permalink/(\d+)", u)
    if m:
        return f"pm_{m.group(1)}"
    m = re.search(r"(?:photo\.php|/photos/)[^?]*[?&]fbid=(\d+)", u, re.I)
    if m:
        return f"ph_{m.group(1)}"
    m = re.search(r"/posts/(\d{8,})", u)
    if m:
        return f"pnum_{m.group(1)}"
    m = re.search(r"/posts/([^/?#]+)", u)
    if m:
        return f"ps_{m.group(1)[:100]}"
    parsed = urlparse(u)
    path = (parsed.path or "").rstrip("/")
    q = parse_qs(parsed.query)
    sig = path
    for k in ("story_fbid", "fbid", "id", "v"):
        if k in q and q[k]:
            sig += f"|{k}={q[k][0]}"
    if len(sig) < 5:
        sig = u[:400]
    return "h_" + hashlib.sha256(sig.encode("utf-8", errors="ignore")).hexdigest()[:24]


def _extract_fb_post_id(url: str) -> str:
    """Alias — dùng khóa chuẩn hóa thay vì MD5 URL thuần (tránh trùng/khác ID cùng bài)."""
    return _canonical_fb_story_key(url)


def _is_preferred_fb_post_url(url: str) -> bool:
    """
    Chỉ giữ URL bài viết thật để crawl nội dung/comment ổn định.
    Loại photo-only URL vì thường không có caption/comment đầy đủ trong pipeline hiện tại.
    """
    u = (url or "").strip().lower()
    if not u:
        return False
    if any(x in u for x in ["/photo/?", "photo.php?fbid=", "/photos/"]):
        return False
    # Reject malformed /posts/<id> where id is too short (e.g. /posts/1)
    m_num = re.search(r"/posts/(\d+)", u)
    if m_num and len(m_num.group(1)) < 8:
        return False
    m_slug = re.search(r"/posts/([^/?#]+)", u)
    if m_slug:
        token = (m_slug.group(1) or "").strip()
        if token.isdigit() and len(token) < 8:
            return False
        if token.lower().startswith("pfbid") and len(token) < 14:
            return False
    return any(
        x in u for x in [
            "story_fbid=",
            "/posts/",
            "/permalink/",
            "/videos/",
            "/reel/",
            "watch/?v=",
            "/share/p/",
            "/share/r/",
        ]
    )


def _normalize_discovered_post_url(url: str) -> str:
    raw = (url or "").strip().replace("&amp;", "&")
    if not raw:
        return ""
    if raw.startswith("/"):
        raw = f"https://mbasic.facebook.com{raw}"
    elif not raw.startswith("http"):
        raw = f"https://mbasic.facebook.com/{raw.lstrip('/')}"

    raw = unwrap_facebook_tracking_url(raw)
    try:
        raw = expand_facebook_share_url(raw)
    except Exception:
        pass
    raw = re.sub(r'https?://(mbasic\.|m\.|web\.)?facebook\.com', "https://www.facebook.com", raw)

    try:
        parsed = urlparse(raw)
        keep = {}
        for k, vals in parse_qs(parsed.query).items():
            key = (k or "").strip().lower()
            if key in {"story_fbid", "id", "fbid", "v"}:
                keep[k] = vals[:1]
        q = urlencode(keep, doseq=True)
        raw = parsed._replace(query=q, fragment="").geturl()
    except Exception:
        pass
    return raw


def _is_direct_fb_post_url(url: str) -> bool:
    """True khi user dán trực tiếp permalink/post URL thay vì link fanpage."""
    normalized = _normalize_discovered_post_url(url)
    return bool(normalized and _is_preferred_fb_post_url(normalized))


def _facebook_access_hint() -> str:
    has_cookie = bool((getattr(settings, "FACEBOOK_COOKIE", "") or "").strip())
    storage_raw = (getattr(settings, "FACEBOOK_STORAGE_STATE", "") or "").strip()
    storage_exists = False
    if storage_raw:
        try:
            from pathlib import Path
            p = Path(storage_raw).expanduser()
            if not p.is_absolute():
                p = Path(__file__).resolve().parents[2] / p
            storage_exists = p.exists() and p.is_file()
        except Exception:
            storage_exists = False
    if storage_exists:
        return "Storage state đã cấu hình nhưng Facebook vẫn không trả bài public; hãy cập nhật lại phiên đăng nhập hoặc thử nguồn public khác."
    if has_cookie:
        return "Cookie Facebook đã cấu hình nhưng có thể hết hạn; hãy cập nhật cookie/storage state nếu nguồn public vẫn bị chặn."
    return "Chưa có cookie/storage state. Với một số nguồn Facebook, hãy cập nhật storage state hoặc thử link public khác."


def _fb_storage_state_file_usable(path) -> bool:
    """File Playwright storage JSON thật (có cookies), không chỉ placeholder trống trong repo."""
    try:
        import json
        from pathlib import Path

        p = Path(path)
        if not p.is_file():
            return False
        if p.stat().st_size < 24:
            return False
        raw = p.read_text(encoding="utf-8", errors="replace")[:900_000]
        data = json.loads(raw)
        cookies = data.get("cookies")
        if isinstance(cookies, list) and len(cookies) >= 1:
            return True
        origins = data.get("origins") or []
        if isinstance(origins, list):
            for o in origins[:30]:
                if isinstance(o, dict):
                    lc = o.get("localStorage") or o.get("cookies")
                    if lc:
                        return True
        return False
    except Exception:
        return False


def _fb_has_auth_credentials() -> bool:
    """Cookie hoặc file storage state Playwright *hợp lệ* — tránh coi file JSON rỗng trong repo là đã đăng nhập."""
    if (getattr(settings, "FACEBOOK_COOKIE", "") or "").strip():
        return True
    storage_raw = (getattr(settings, "FACEBOOK_STORAGE_STATE", "") or "").strip()
    try:
        from pathlib import Path

        paths: list[Path] = []
        if storage_raw:
            p = Path(storage_raw).expanduser()
            if not p.is_absolute():
                p = Path(__file__).resolve().parents[2] / p
            paths.append(p)
        else:
            default_path = Path(__file__).resolve().parents[1] / "facebook_storage_state.json"
            paths.append(default_path)
        for p in paths:
            if _fb_storage_state_file_usable(p):
                return True
    except Exception:
        pass
    return False


def _sanitize_fb_post_url_for_crawl(url: str) -> str:
    """
    Chuẩn hóa URL bài viết trước khi crawl:
    - bỏ escape thừa kiểu \\[0\\]
    - bỏ query tracking (__cft__, __tn__, fbclid...) chỉ giữ khóa ID cần thiết
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    raw = raw.replace("\\[", "[").replace("\\]", "]").replace("&amp;", "&")
    try:
        parsed = urlparse(raw)
        keep: dict[str, list[str]] = {}
        for k, vals in parse_qs(parsed.query).items():
            lk = (k or "").lower().strip()
            if lk in {"story_fbid", "id", "fbid", "v"} and vals:
                keep[k] = vals[:1]
        raw = parsed._replace(query=urlencode(keep, doseq=True), fragment="").geturl()
    except Exception:
        pass
    return _normalize_discovered_post_url(raw)


def _is_login_wall(html: str) -> bool:
    lower = html.lower()
    hits = sum(1 for s in _LOGIN_WALL_SIGNALS if s in lower)
    # Also check for the interstitial div directly
    if 'unsupported-interstitial' in lower:
        return True
    return hits >= 2


def _strip_html(html: str) -> str:
    import html as html_mod
    text = re.sub(r'<script[^>]*>.*?</script>', ' ', html, flags=re.S | re.I)
    text = re.sub(r'<style[^>]*>.*?</style>', ' ', text, flags=re.S | re.I)
    text = re.sub(r'<[^>]+>', '\n', text)
    text = html_mod.unescape(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return '\n'.join(lines)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:32]


def _comment_identity_hash(text: str, username: str = "") -> str:
    base = f"{(username or '').strip().lower()}|{(text or '').strip().lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:32]


def _pipeline_min_markdown_chars() -> int:
    return max(40, int(getattr(settings, "PAGE_MONITOR_MIN_MARKDOWN_CHARS", 80) or 80))


def _pipeline_min_html_chars() -> int:
    return max(200, int(getattr(settings, "PAGE_MONITOR_MIN_RAW_HTML_CHARS", 1200) or 1200))


def _pipeline_retry_attempts() -> int:
    return max(1, min(3, int(getattr(settings, "PAGE_MONITOR_PIPELINE_RETRY_ATTEMPTS", 2) or 2)))


def _pipeline_retry_backoff_seconds(attempt: int) -> float:
    base = max(0.4, float(getattr(settings, "PAGE_MONITOR_PIPELINE_RETRY_BASE_SECONDS", 1.2) or 1.2))
    return min(6.0, base * max(1.0, attempt))


def _scan_post_retry_attempts() -> int:
    return max(1, min(3, int(getattr(settings, "PAGE_MONITOR_SCAN_RETRY_ATTEMPTS", 2) or 2)))


def _scan_post_retry_backoff_seconds(attempt: int) -> float:
    base = max(0.5, float(getattr(settings, "PAGE_MONITOR_SCAN_RETRY_BASE_SECONDS", 1.0) or 1.0))
    return min(6.0, base * max(1.0, attempt))


def _log_reason(reason: str, **fields: Any) -> None:
    extras = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None and v != "")
    if extras:
        logger.info("reason=%s %s", reason, extras)
    else:
        logger.info("reason=%s", reason)


def _set_page_scan_state(
    db: Session,
    page: MonitoredPage,
    status: str,
    message: str,
    *,
    found_count: int | None = None,
    started: bool = False,
    finished: bool = False,
    error_code: str | None = None,
    health_status: str | None = None,
    commit: bool = False,
) -> None:
    """Persist user-visible scan progress. Keep best-effort so crawl never fails because of status writes."""

    def _apply_fields() -> None:
        page.scan_status = status
        page.scan_message = (message or "")[:1000]
        msg_low = (message or "").lower()
        if health_status:
            page.health_status = health_status
        elif status in {"success"}:
            page.health_status = "healthy"
        elif status in {"partial"}:
            page.health_status = "degraded"
        elif status in {"scanning", "discovering", "processing", "crawling"}:
            page.health_status = "crawling"
        elif status == "failed":
            if "cookie" in msg_low or "session" in msg_low or "storage state" in msg_low:
                page.health_status = "needs_cookie"
            elif "login" in msg_low or "đăng nhập" in msg_low or "checkpoint" in msg_low:
                page.health_status = "needs_cookie"
            elif "chặn" in msg_low or "blocked" in msg_low or "rate" in msg_low:
                page.health_status = "blocked"
            elif "url" in msg_low or "không nhận diện" in msg_low:
                page.health_status = "invalid_url"
            else:
                page.health_status = "degraded"
        if error_code:
            page.last_error_code = error_code
        elif status == "failed":
            if "login" in msg_low or "đăng nhập" in msg_low or "checkpoint" in msg_low:
                page.last_error_code = "login_required"
            elif "cookie" in msg_low or "session" in msg_low or "storage state" in msg_low:
                page.last_error_code = "needs_cookie"
            elif "chặn" in msg_low or "blocked" in msg_low:
                page.last_error_code = "blocked"
            elif "không nhận diện" in msg_low:
                page.last_error_code = "invalid_url"
            elif "parser" in msg_low or "không nhận dạng" in msg_low:
                page.last_error_code = "parser_failed"
            else:
                page.last_error_code = "crawl_failed"
        elif status == "success":
            page.last_error_code = None
        if found_count is not None:
            page.scan_found_count = max(0, int(found_count))
            page.latest_posts_count = max(0, int(found_count))
        now = datetime.utcnow()
        if started:
            page.scan_started_at = now
            page.scan_finished_at = None
        if finished:
            page.scan_finished_at = now
            if page.scan_started_at:
                try:
                    page.crawl_duration_seconds = max(0.0, (now - page.scan_started_at).total_seconds())
                except Exception:
                    pass
            if status == "success":
                page.last_success_at = now

    sqlite_mode = settings.DATABASE_URL.startswith("sqlite")
    max_attempts = 8 if sqlite_mode else 2

    try:
        for attempt in range(max_attempts):
            _apply_fields()
            try:
                db.flush()
                if commit:
                    db.commit()
                return
            except OperationalError as oe:
                msg = str(oe).lower()
                if sqlite_mode and ("locked" in msg or "busy" in msg) and attempt < max_attempts - 1:
                    logger.info(
                        "scan state sqlite busy page_id=%s attempt=%s/%s",
                        getattr(page, "id", None),
                        attempt + 1,
                        max_attempts,
                    )
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    time.sleep(0.04 * (2**attempt))
                    continue
                raise
    except Exception as exc:
        logger.info("scan state update skipped page_id=%s: %s", getattr(page, "id", None), exc)
        try:
            db.rollback()
        except Exception:
            pass


def _is_missing_post_content(text: Optional[str]) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return True
    if len(t) < 20:
        return True
    if "nội dung bài viết chưa trích xuất được" in t:
        return True
    if t in {"(không có nội dung)", "không có nội dung"}:
        return True
    return False


# ---------------------------------------------------------------------------
# Facebook page crawling
# ---------------------------------------------------------------------------

def _fetch_mbasic_html(url: str, timeout: int = 20) -> tuple[str | None, str]:
    """Fetch mbasic.facebook.com page. Returns (html, error_code); error_code '' when OK."""
    headers = {
        "User-Agent": _MBASIC_UA,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.9",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Upgrade-Insecure-Requests": "1",
    }
    cookie = (getattr(settings, "FACEBOOK_COOKIE", "") or "").strip()
    if cookie:
        headers["Cookie"] = cookie
    t0 = time.monotonic()
    try:
        session = requests.Session()
        resp = session.get(url, headers=headers, timeout=timeout, allow_redirects=False)

        max_redirects = 5
        while resp.is_redirect and max_redirects > 0:
            location = resp.headers.get("Location", "")
            if not location.startswith("http"):
                dur_ms = (time.monotonic() - t0) * 1000
                logger.info(
                    "[fb_fetch] platform=facebook stage=mbasic outcome=blocked url=%s duration_ms=%.0f error_code=redirect_non_http",
                    url[:200],
                    dur_ms,
                )
                return None, "blocked"
            resp = session.get(location, headers=headers, timeout=timeout, allow_redirects=False)
            max_redirects -= 1

        dur_ms = (time.monotonic() - t0) * 1000
        if resp.status_code >= 400:
            code = "blocked" if resp.status_code in (403, 429) else "http_error"
            logger.info(
                "[fb_fetch] platform=facebook stage=mbasic outcome=http_error url=%s duration_ms=%.0f error_code=%s http_status=%s",
                url[:200],
                dur_ms,
                code,
                resp.status_code,
            )
            return None, code

        html = resp.text
        if _is_login_wall(html):
            logger.info(
                "[fb_fetch] platform=facebook stage=mbasic outcome=login_wall url=%s duration_ms=%.0f error_code=login_wall",
                url[:200],
                dur_ms,
            )
            return None, "login_wall"
        if len(html) < 300:
            logger.info(
                "[fb_fetch] platform=facebook stage=mbasic outcome=empty url=%s duration_ms=%.0f error_code=empty_response chars=%s",
                url[:200],
                dur_ms,
                len(html),
            )
            return None, "empty_response"

        logger.info(
            "[fb_fetch] platform=facebook stage=mbasic outcome=ok url=%s duration_ms=%.0f chars=%s",
            url[:200],
            dur_ms,
            len(html),
        )
        return html, ""
    except RequestsTimeout:
        dur_ms = (time.monotonic() - t0) * 1000
        logger.warning(
            "[fb_fetch] platform=facebook stage=mbasic outcome=timeout url=%s duration_ms=%.0f error_code=timeout",
            url[:200],
            dur_ms,
        )
        return None, "timeout"
    except Exception as e:
        dur_ms = (time.monotonic() - t0) * 1000
        logger.warning(
            "[fb_fetch] platform=facebook stage=mbasic outcome=error url=%s duration_ms=%.0f error_code=network_error detail=%s",
            url[:200],
            dur_ms,
            e,
        )
        return None, "network_error"


def _extract_page_name(html: str) -> str:
    m = re.search(r'<title[^>]*>([^<]+)</title>', html, re.I)
    if m:
        name = m.group(1).strip()
        name = re.sub(r'\s*[\|–-]\s*Facebook$', '', name)
        name = name.strip()
        # Detect Facebook error/system pages (not real page names)
        error_names = {
            "lỗi", "error", "log in", "đăng nhập", "facebook",
            "không tìm thấy", "page not found", "content not found",
            "nội dung này hiện không", "this content isn",
        }
        if name.lower() in error_names or len(name) < 2:
            return ""
        return name
    return ""


def _looks_invalid_page_name(name: str) -> bool:
    n = (name or "").strip().lower()
    if not n:
        return True
    # Placeholder names from fast-add should be considered temporary and auto-repaired.
    if n.startswith("facebook profile"):
        return True
    if n in {"facebook page", "facebook group"}:
        return True
    if "profile php" in n and "id=" in n:
        return True
    if "profile.php" in n and "id=" in n:
        return True
    if n in {"facebook", "error", "lỗi"}:
        return True
    return False


def _extract_fb_name_from_markdown(markdown: str) -> str:
    if not markdown:
        return ""
    lines = [ln.strip() for ln in markdown.splitlines() if ln.strip()]
    for ln in lines[:200]:
        # Ưu tiên heading dạng "# BLV Anh Quân"
        m = re.match(r"^#{1,3}\s+(.+?)\s*$", ln)
        if m:
            cand = m.group(1).strip()
            cand = re.sub(r"\s*[\|–-]\s*Facebook$", "", cand, flags=re.I).strip()
            if len(cand) >= 2 and not _looks_invalid_page_name(cand):
                return cand
        # Hoặc dòng link bôi đậm dạng "[**Tên Trang**](https://www.facebook.com/...)"
        m = re.search(r"\[\*\*([^\]]{2,120})\*\*\]\(https?://(?:www\.|web\.)?facebook\.com/[^)]+\)", ln, re.I)
        if m:
            cand = m.group(1).strip()
            if len(cand) >= 2 and not _looks_invalid_page_name(cand):
                return cand
    return ""


def _extract_fb_avatar_from_markdown(markdown: str) -> str:
    """
    Chọn ảnh đại diện trang từ markdown Crawl4AI.
    """
    if not markdown:
        return ""
    img_rx = re.compile(r"!\[[^\]]*\]\((https?://[^)]+)\)")
    cands: list[str] = []
    for m in img_rx.finditer(markdown):
        u = (m.group(1) or "").strip()
        if not u.startswith("http"):
            continue
        low = u.lower()
        if "static.xx.fbcdn" in low or "emoji" in low or "data:image" in low:
            continue
        if "scontent" not in low and "fbcdn" not in low:
            continue
        cands.append(u)
        if len(cands) >= 30:
            break
    if not cands:
        return ""
    # Ưu tiên ảnh vuông cỡ vừa (avatar thường là s320x320 / fb50)
    for u in cands:
        if re.search(r"s(160|240|320|480)x\1", u, re.I) or "fb50" in u.lower():
            return u
    return cands[0]


def _fallback_page_name_from_slug(slug: str) -> str:
    s = (slug or "").strip()
    if s.startswith("profile.php"):
        sid = parse_qs(s.split("?", 1)[1]).get("id", [""])[0] if "?" in s else ""
        sid = sid.strip()
        return f"Facebook Profile {sid}" if sid else "Facebook Profile"
    if s.startswith("groups/"):
        grp = s.split("/", 1)[1].strip()
        return grp.replace(".", " ").replace("-", " ").title() if grp else "Facebook Group"
    raw_slug = s.split("/")[-1] if s else ""
    return raw_slug.replace(".", " ").replace("-", " ").title() if raw_slug else "Facebook Page"


def _fallback_social_name_from_url(url: str, platform: str) -> str:
    if platform == "facebook":
        return _fallback_page_name_from_slug(_extract_page_slug(url))
    if platform == "youtube":
        low = (url or "").lower()
        if "/@" in low:
            m = re.search(r"/@([^/?#]+)", low)
            if m:
                return f"YouTube @{m.group(1)}"
        if "/channel/uc" in low:
            m = re.search(r"/channel/(uc[a-z0-9_-]+)", low, re.I)
            if m:
                return f"YouTube {m.group(1)[:18]}…"
        return "YouTube Channel"
    if platform == "reddit":
        sub = extract_subreddit_name(url)
        return f"r/{sub}" if sub else "Reddit"
    slug = _extract_public_social_slug(url).strip("@/")
    cleaned = re.sub(r"[-_.]+", " ", slug).strip().title()
    return f"{cleaned} ({platform.title()})" if cleaned else platform.title()


def _crawl_page_meta_via_crawl4ai(slug: str) -> dict[str, str]:
    """
    Lấy name + avatar từ Crawl4AI khi mbasic/m.facebook không ổn định.
    """
    out = {"name": "", "avatar_url": ""}
    if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        return out
    try:
        data = crawl4ai_url(f"https://www.facebook.com/{slug}", timeout=60)
        title = (data.get("title") or "").strip()
        title = re.sub(r"\s*[\|–-]\s*Facebook$", "", title, flags=re.I).strip()
        if title and not _looks_invalid_page_name(title):
            out["name"] = title
        md = (data.get("markdown") or "").strip()
        if md:
            if not out["name"]:
                out["name"] = _extract_fb_name_from_markdown(md)
            out["avatar_url"] = _extract_fb_avatar_from_markdown(md)
    except Exception:
        return out
    return out


def discover_posts_from_page(
    page_slug: str,
    max_posts: int = 10,
    *,
    crawl4ai_timeout: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Crawl mbasic.facebook.com/<page_slug> and extract post URLs.
    Falls back to Crawl4AI headless browser if mbasic fails (login_wall không cookie → fail-fast).
    Returns (posts, meta) — meta có error_code / needs_cookie cho API & UI.
    """
    meta: dict[str, Any] = {
        "platform": "facebook",
        "stage": "mbasic",
        "error_code": None,
        "needs_cookie": False,
        "partial": False,
        "fallback": None,
        "duration_ms": {},
    }
    try:
        from backend.services.facebook_graph_service import try_discover_posts_via_graph

        g_posts, g_meta = try_discover_posts_via_graph(page_slug, max_posts)
        if g_posts:
            meta["stage"] = "graph_api"
            meta["fallback"] = "graph_api"
            meta["partial"] = len(g_posts) < max(1, min(max_posts, _target_post_count()))
            meta["graph_note"] = g_meta.get("note")
            meta["duration_ms"]["graph"] = float(g_meta.get("duration_ms") or 0)
            return g_posts, meta
    except Exception as e:
        logger.info("Facebook Graph discover không dùng được (tiếp tục mbasic): %s", e)

    mbasic_url = _to_mbasic_url(page_slug)
    c4ai_to = crawl4ai_timeout if crawl4ai_timeout is not None else 120
    c4ai_to = max(25, min(300, int(c4ai_to)))

    logger.info(f"Discovering posts from: {mbasic_url}")
    t_m = time.monotonic()
    html, mb_err = _fetch_mbasic_html(mbasic_url)
    meta["duration_ms"]["mbasic"] = round((time.monotonic() - t_m) * 1000, 1)

    if getattr(settings, "FACEBOOK_LOGIN_WALL_FAIL_FAST", False) and mb_err == "login_wall":
        meta["error_code"] = "login_wall"
        meta["needs_cookie"] = True
        meta["stage"] = "mbasic"
        logger.info(
            "[fb_discover] FACEBOOK_LOGIN_WALL_FAIL_FAST slug=%s — bỏ qua Crawl4AI",
            page_slug,
        )
        return [], meta

    if mb_err == "login_wall" and not _fb_has_auth_credentials():
        meta["error_code"] = "login_wall"
        meta["needs_cookie"] = True
        meta["stage"] = "mbasic"
        logger.info(
            "[fb_discover] platform=facebook slug=%s outcome=fail_fast error_code=login_wall needs_cookie=true",
            page_slug,
        )
        return [], meta

    if not html:
        if mb_err == "login_wall":
            cap = max(15, min(120, int(getattr(settings, "PAGE_MONITOR_LOGIN_WALL_C4AI_TIMEOUT", 40) or 40)))
            if c4ai_to > cap:
                c4ai_to = cap
        if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
            logger.warning(
                "[fb_discover] mbasic code=%s — bỏ Crawl4AI (REPUTA_FACEBOOK_BROWSER_CRAWL=false) url=%s",
                mb_err or "-",
                mbasic_url[:120],
            )
            meta["error_code"] = "login_wall" if mb_err == "login_wall" else (mb_err or "mbasic_failed")
            meta["stage"] = "mbasic"
            meta["fallback"] = None
            return [], meta
        logger.warning(
            "[fb_discover] mbasic code=%s — Crawl4AI fallback timeout=%ss url=%s",
            mb_err or "-",
            c4ai_to,
            mbasic_url[:120],
        )
        t_c = time.monotonic()
        fb_posts = _discover_posts_via_crawl4ai(page_slug, max_posts, timeout=c4ai_to)
        meta["duration_ms"]["c4ai"] = round((time.monotonic() - t_c) * 1000, 1)
        meta["stage"] = "c4ai"
        meta["fallback"] = "c4ai"
        if not fb_posts:
            meta["error_code"] = "login_wall" if mb_err == "login_wall" else (mb_err or "mbasic_failed")
        else:
            meta["partial"] = len(fb_posts) < max(1, min(max_posts, _target_post_count()))
        return fb_posts, meta

    logger.info(f"Got HTML ({len(html)} chars) from {mbasic_url}")

    # Debug: save HTML for inspection
    try:
        import pathlib
        pathlib.Path("debug_mbasic_page.html").write_text(html[:80000], encoding="utf-8")
    except Exception:
        pass

    # Step 1: Extract ALL href links from the HTML
    all_hrefs = re.findall(r'href="([^"]+)"', html)
    logger.info(f"Found {len(all_hrefs)} total links in page HTML")

    # Step 2: Filter for links that look like Facebook post URLs
    post_url_patterns = [
        re.compile(r'story_fbid=', re.I),
        re.compile(r'/posts/', re.I),
        re.compile(r'/permalink/\d', re.I),
        re.compile(r'/videos/\d', re.I),
        re.compile(r'/reel/', re.I),
        re.compile(r'watch/\?v=', re.I),
    ]

    # Links to EXCLUDE (navigation, reactions, settings, etc)
    exclude_patterns = [
        re.compile(r'comment_id=', re.I),
        re.compile(r'/reply/', re.I),
        re.compile(r'/react[/?]', re.I),
        re.compile(r'/like[/?]', re.I),
        re.compile(r'/share[/?]', re.I),
        re.compile(r'/remove', re.I),
        re.compile(r'/report', re.I),
        re.compile(r'/settings', re.I),
        re.compile(r'login', re.I),
        re.compile(r'mbasic\.facebook\.com/$', re.I),
    ]

    posts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for href in all_hrefs:
        href_decoded = href.replace('&amp;', '&')

        # Check if this href matches any post pattern
        is_post = any(p.search(href_decoded) for p in post_url_patterns)
        if not is_post:
            continue

        # Check exclusions
        is_excluded = any(p.search(href_decoded) for p in exclude_patterns)
        if is_excluded:
            continue

        full_url = _normalize_discovered_post_url(href_decoded)

        if not _is_preferred_fb_post_url(full_url):
            continue

        fb_id = _extract_fb_post_id(full_url)
        if fb_id in seen_ids:
            continue
        seen_ids.add(fb_id)

        www_url = _normalize_discovered_post_url(full_url)

        posts.append({
            "post_url": www_url,
            "fb_post_id": fb_id,
            "snippet": "",
            "author_name": "",
        })
        if len(posts) >= max_posts:
            break

    # Step 3: If still no posts found, try "Full Story" / "Xem bản đầy đủ" links
    if not posts:
        story_pattern = re.compile(
            r'href="([^"]+)"[^>]*>\s*(?:Full Story|Xem bản đầy đủ|Bài viết đầy đủ|Toàn bộ)',
            re.I,
        )
        for m in story_pattern.finditer(html):
            href = m.group(1).replace('&amp;', '&')
            full_url = _normalize_discovered_post_url(href)
            if not _is_preferred_fb_post_url(full_url):
                continue
            fb_id = _extract_fb_post_id(full_url)
            if fb_id in seen_ids:
                continue
            seen_ids.add(fb_id)
            www_url = _normalize_discovered_post_url(full_url)
            posts.append({
                "post_url": www_url,
                "fb_post_id": fb_id,
                "snippet": "",
                "author_name": "",
            })
            if len(posts) >= max_posts:
                break

    logger.info(f"Discovered {len(posts)} posts from mbasic for {page_slug}")

    # Step 4: Nếu quá ít bài thì bổ sung từ Crawl4AI để đảm bảo luôn có >= target bài gần nhất.
    min_required = min(max_posts, _target_post_count())
    if len(posts) < min_required:
        logger.info(
            "mbasic found %s/%s posts for %s, trying Crawl4AI fallback...",
            len(posts),
            min_required,
            page_slug,
        )
        t_fb = time.monotonic()
        fallback_posts = _discover_posts_via_crawl4ai(page_slug, max_posts, timeout=c4ai_to)
        meta["duration_ms"]["c4ai_fallback"] = round((time.monotonic() - t_fb) * 1000, 1)
        if fallback_posts:
            meta["fallback"] = "c4ai"
        for fp in fallback_posts:
            normalized = _normalize_discovered_post_url(fp.get("post_url") or "")
            if not _is_preferred_fb_post_url(normalized):
                continue
            fb_id = _extract_fb_post_id(normalized)
            if fb_id in seen_ids:
                continue
            seen_ids.add(fb_id)
            posts.append({
                "post_url": normalized,
                "fb_post_id": fb_id,
                "snippet": (fp.get("snippet") or "").strip(),
                "author_name": (fp.get("author_name") or "").strip(),
            })
            if len(posts) >= max_posts:
                break

    if not posts:
        meta["error_code"] = "no_public_posts_found"
        _log_reason(
            "discover_no_posts",
            page_slug=page_slug,
            html_chars=len(html or ""),
            hint=_facebook_access_hint(),
        )
    else:
        meta["partial"] = len(posts) < min_required
    return posts, meta


def _discover_posts_via_crawl4ai(
    page_slug: str,
    max_posts: int = 10,
    *,
    timeout: int = 120,
) -> list[dict[str, Any]]:
    """Fallback: use Crawl4AI headless browser to discover posts from a fanpage."""
    if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        logger.info("[fb_discover] Crawl4AI fallback tắt (REPUTA_FACEBOOK_BROWSER_CRAWL=false) slug=%s", page_slug)
        return []
    try:
        from backend.utils.crawl4ai_runner import crawl4ai_url
    except ImportError:
        logger.warning("Crawl4AI not available for fallback")
        return []

    page_url = f"https://www.facebook.com/{page_slug}"
    t0 = time.monotonic()
    try:
        to = max(25, min(300, int(timeout)))
        data = crawl4ai_url(page_url, timeout=to, facebook_force_enhanced=True)
    except Exception as e:
        logger.warning(
            "[fb_fetch] platform=facebook stage=c4ai outcome=error slug=%s duration_ms=%.0f error=%s",
            page_slug,
            (time.monotonic() - t0) * 1000,
            e,
        )
        return []

    markdown = (data.get("markdown") or "").strip()
    raw_html = (data.get("raw_html") or "").strip()
    fb_links = data.get("fb_post_links") or []

    logger.info(
        "[fb_fetch] platform=facebook stage=c4ai outcome=ok slug=%s duration_ms=%.0f md_chars=%s html_chars=%s",
        page_slug,
        (time.monotonic() - t0) * 1000,
        len(markdown),
        len(raw_html),
    )

    # Debug: save for inspection
    try:
        import pathlib
        pathlib.Path("debug_crawl4ai_page.md").write_text(markdown[:80000], encoding="utf-8")
    except Exception:
        pass

    # Extract post URLs from markdown + fb_post_links (extracted from raw HTML in subprocess)
    posts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _append_candidate(candidate_url: str, snippet: str = "", author_name: str = "") -> bool:
        normalized = _normalize_discovered_post_url(candidate_url)
        if not _is_preferred_fb_post_url(normalized):
            return False
        fb_id = _extract_fb_post_id(normalized)
        if fb_id in seen_ids:
            return False
        seen_ids.add(fb_id)
        posts.append({
            "post_url": normalized,
            "fb_post_id": fb_id,
            "snippet": snippet.strip(),
            "author_name": author_name.strip(),
        })
        return True

    # Method A: Use pre-extracted fb_post_links from HTML.
    # Important: normalize first (expand /share/* to canonical post URL) before filtering.
    fb_links = data.get("fb_post_links") or []
    for link in fb_links:
        _append_candidate(link)
        if len(posts) >= max_posts:
            break

    if posts:
        logger.info(f"Crawl4AI discovered {len(posts)} posts from HTML links for {page_slug}")
        return posts

    # Method B: Extract from markdown text
    url_patterns = [
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/[^)\s"]*?/posts/[^)\s"]+'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/[^)\s"]*?story_fbid=[^)\s"]+'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/[^)\s"]*?/permalink/\d+[^)\s"]*'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/[^)\s"]*?/videos/\d+[^)\s"]*'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/[^)\s"]*?/reel/[^)\s"]+'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/watch/\?v=\d+[^)\s"]*'),
        re.compile(r'https?://(?:www\.|web\.)?facebook\.com/share/[pr]/[^)\s"]+'),
    ]

    for pattern in url_patterns:
        for m in pattern.finditer(markdown):
            url = m.group(0).rstrip(')')
            _append_candidate(url)
            if len(posts) >= max_posts:
                break
        if len(posts) >= max_posts:
            break

    # Method C: Parse post IDs from raw HTML/JSON payload and reconstruct canonical post URL.
    if len(posts) < max_posts and raw_html:
        profile_id = ""
        if page_slug.startswith("profile.php"):
            try:
                profile_id = parse_qs(page_slug.split("?", 1)[1]).get("id", [""])[0].strip()
            except Exception:
                profile_id = ""
        numeric_ids: list[str] = []
        for pat in (
            r'"top_level_post_id"\s*:\s*"(\d{8,})"',
            r'"mf_story_key"\s*:\s*"(\d{8,})"',
            r'"story_fbid"\s*:\s*"(\d{8,})"',
            r'"post_id"\s*:\s*"(\d{8,})"',
        ):
            numeric_ids.extend(re.findall(pat, raw_html, flags=re.I))
        for pid in numeric_ids:
            # profile.php cannot use /posts/<id> form; reconstruct as story URL with id.
            if profile_id:
                url = f"https://www.facebook.com/story.php?story_fbid={pid}&id={profile_id}"
            else:
                url = f"https://www.facebook.com/{page_slug}/posts/{pid}"
            if not _is_preferred_fb_post_url(url):
                continue
            fb_id = _extract_fb_post_id(url)
            if fb_id in seen_ids:
                continue
            seen_ids.add(fb_id)
            posts.append({
                "post_url": url,
                "fb_post_id": fb_id,
                "snippet": "",
                "author_name": "",
            })
            if len(posts) >= max_posts:
                break

    # Method D: Raw HTML often contains escaped Facebook URLs that markdown extraction misses.
    if len(posts) < max_posts and raw_html:
        raw_candidates = re.findall(
            r'https?:\\?/\\?/(?:www\\?\.|web\\?\.|m\\?\.)?facebook\\?\.com\\?/[^"\s<>]+',
            raw_html,
            flags=re.I,
        )
        raw_candidates += re.findall(
            r'https?://(?:www\.|web\.|m\.)?facebook\.com/[^"\s<>]+',
            raw_html,
            flags=re.I,
        )
        for cand in raw_candidates:
            cand = cand.replace("\\/", "/").replace("\\u0025", "%")
            if not any(marker in cand.lower() for marker in ("story_fbid", "/posts/", "/permalink/", "/videos/", "/reel/", "/share/p/", "/share/r/")):
                continue
            _append_candidate(cand)
            if len(posts) >= max_posts:
                break

    if len(posts) < max_posts and (not markdown or len(markdown) < 100) and not fb_links and not raw_html:
        logger.info(f"Crawl4AI returned too little content for {page_slug}")

    if not posts:
        _log_reason(
            "crawl4ai_discover_no_posts",
            page_slug=page_slug,
            markdown_chars=len(markdown),
            raw_html_chars=len(raw_html),
            fb_links=len(fb_links),
            hint=_facebook_access_hint(),
        )
    logger.info(f"Crawl4AI discovered {len(posts)} posts from {page_slug}")
    return posts


def _build_comment_trend_summary(pos: int, neg: int, neu: int) -> str:
    """Một dòng mô tả xu hướng cảm xúc theo bình luận (hiển thị trên UI)."""
    total = pos + neg + neu
    if total == 0:
        return "Chưa thu thập đủ bình luận để phân tích xu hướng."
    neg_r = neg / total
    pos_r = pos / total
    if neg_r >= 0.35:
        return (
            f"Xu hướng tiêu cực: {neg}/{total} bình luận tiêu cực (~{neg_r * 100:.0f}%). "
            "Nên theo dõi phản hồi và xử lý kịp thời."
        )
    if pos_r >= 0.45:
        return f"Xu hướng tích cực: khoảng {pos}/{total} bình luận mang sắc thái tích cực."
    return (
        f"Xu hướng trung lập/hỗn hợp: tích cực {pos}, tiêu cực {neg}, trung lập {neu} / {total} bình luận."
    )


def build_post_action_recommendation(pos: int, neg: int, neu: int) -> str:
    """Gợi ý hành động cho admin trang (hiển thị chi tiết bài)."""
    total = pos + neg + neu
    if total == 0:
        return "Chưa đủ bình luận để gợi ý cụ thể. Hãy quét lại sau để hệ thống thu thêm dữ liệu."
    neg_r = neg / total
    risk = score_content_risk(negative_ratio=neg_r, comment_count=total)
    if risk["level"] in {"CRITICAL", "HIGH"}:
        return " ".join(suggested_actions_for_risk(risk["level"], neg_r)[:2])
    pos_r = pos / total
    if neg_r >= 0.35:
        return (
            "Gợi ý: ưu tiên phản hồi công khai các ý phản đối, làm rõ thông tin sai lệch; "
            "ghim/ghi nhận ý xây dựng; tránh đôi co công khai — chuyển sang tin nhắn khi cần."
        )
    if pos_r >= 0.45:
        return (
            "Gợi ý: duy trì giọng điệu đang được đón nhận; cảm ơn người ủng hộ; "
            "có thể pin bình luận tích cực nổi bật để củng cố cộng đồng."
        )
    return (
        "Gợi ý: trả lời có chọn lọc các câu hỏi và luồng tranh luận trọng điểm; "
        "dùng dữ kiện/nguồn rõ ràng; theo dõi thêm sau vài chu kỳ quét để đánh giá xu hướng."
    )


def assess_post_trend_with_content(
    content_text: Optional[str],
    pos: int,
    neg: int,
    neu: int,
    post_sentiment: Optional[str] = None,
) -> dict[str, Any]:
    """
    Đánh giá khách quan xu hướng bình luận + nhận diện chủ đề từ nội dung bài,
    trả về cảnh báo / hành động cụ thể khi luồng tiêu cực đáng kể.
    """
    total = pos + neg + neu
    base = (content_text or "").lower()[:2400]

    theme_checks: list[tuple[str, list[str]]] = [
        ("Chính trị & xã hội", ["chính phủ", "quốc hội", "bầu cử", "đảng ", "nghị định", "luật ", "dư luận", "xã hội"]),
        ("Sức khỏe & y tế", ["bệnh", "vaccine", "thuốc", "bác sĩ", "dịch ", "sức khỏe", "bệnh viện"]),
        ("Tiêu dùng & thương hiệu", ["lỗi", "hỏng", "đổi trả", "scam", "chất lượng", "khách hàng", "sản phẩm"]),
        ("Giáo dục", ["học sinh", "trường ", "thi cử", "điểm ", "đại học"]),
        ("Du lịch — địa phương", ["du lịch", "khách ", "cảnh quan", "an toàn"]),
    ]
    themes_hit: list[str] = []
    for label, kws in theme_checks:
        if any(k in base for k in kws):
            themes_hit.append(label)
    theme_label = " · ".join(themes_hit[:2]) if themes_hit else "Chung / không xác định rõ chủ đề"

    if total == 0:
        return {
            "headline": "Chưa đủ dữ liệu bình luận",
            "summary": "Chưa có mẫu để đánh giá xu hướng khách quan.",
            "signal": "unknown",
            "theme_label": theme_label,
            "confidence_note": "Cần thu thập thêm bình luận (tăng cap quét rồi quét lại).",
            "action_items": [
                "Chạy «Quét ngay» cho trang này để lấy thêm mẫu.",
            ],
        }

    neg_r = neg / total
    pos_r = pos / total
    neu_r = neu / total

    if neg_r >= 0.45:
        signal = "critical"
        headline = "Xu hướng tiêu cực chiếm ưu thế"
    elif neg_r >= 0.35:
        signal = "risk"
        headline = "Thiên hướng tiêu cực rõ — cần can thiệp truyền thông"
    elif neg_r >= 0.25:
        signal = "watch"
        headline = "Góc tiêu cực đáng theo dõi"
    elif pos_r >= 0.45:
        signal = "healthy"
        headline = "Xu hướng tích cực nổi bật"
    else:
        signal = "mixed"
        headline = "Xu hướng hỗn hợp / cân bằng"

    if (post_sentiment or "").lower() == "negative" and neg_r >= 0.28:
        headline = f"{headline} — nội dung bài cũng mang sắc thái tiêu cực"
        if signal in ("watch", "mixed"):
            signal = "risk"

    summary = (
        f"Phân tích trên {total} bình luận đã lưu: khoảng {pos_r * 100:.0f}% mang sắc thái tích cực, "
        f"{neg_r * 100:.0f}% tiêu cực, {neu_r * 100:.0f}% trung lập. "
        f"Gợi ý chủ đề từ nội dung bài: {theme_label}."
    )
    if total < 20:
        summary += " (Mẫu dưới 20 — mang tính tham khảo, nên thu thập thêm để kết luận chắc hơn.)"

    action_items: list[str] = []
    if signal in ("risk", "critical"):
        action_items.append(
            "Ưu tiên một phản hồi công khai ngắn, điềm tĩnh: ghi nhận ý lo ngại, không đối đáp kích động."
        )
        if any(x in theme_label for x in ("Chính trị", "xã hội")):
            action_items.append(
                "Chủ đề nhạy cảm: trích dẫn nguồn tin đáng tin cậy; tránh tranh luận dài; có thể chuyển chi tiết sang tin nhắn."
            )
        elif "Sức khỏe" in theme_label:
            action_items.append(
                "Tránh tư vấn y khoa chi tiết; khuyến nghị nguồn y tế chính thống; sửa ngay thông tin sai (nếu có) trong một bình luận ghim."
            )
        elif "Tiêu dùng" in theme_label:
            action_items.append(
                "Công khai quy trình xử lý khiếu nại; mời khách cung cấp mã đơn/ảnh qua tin nhắn; tránh khẩu chiến công khai."
            )
        elif "Giáo dục" in theme_label:
            action_items.append(
                "Làm rõ quy định/thực tế từng ý phản biện; tránh phủ nhật cảm xúc phụ huynh/học sinh."
            )
        else:
            action_items.append(
                "Tách luồng công kích cá nhân: đề nghị bình luận tập trung vào vấn đề; ghim FAQ nếu lặp lại."
            )
        action_items.append(build_post_action_recommendation(pos, neg, neu))
    elif signal == "watch":
        action_items.append(
            "Theo dõi thêm một chu kỳ quét; nếu tỷ lệ tiêu cực tiếp tục tăng, áp dụng phản hồi có cấu trúc như khuyến nghị ở mức rủi ro."
        )
        action_items.append(build_post_action_recommendation(pos, neg, neu))
    else:
        action_items.append(build_post_action_recommendation(pos, neg, neu))

    # Trùng lặp gần nhau
    seen: set[str] = set()
    uniq: list[str] = []
    for a in action_items:
        k = a[:80]
        if k not in seen:
            seen.add(k)
            uniq.append(a)

    return {
        "headline": headline,
        "summary": summary,
        "signal": signal,
        "theme_label": theme_label,
        "confidence_note": None if total >= 30 else "Gợi ý: từ ~30 bình luận trở lên, đánh giá ổn định hơn.",
        "action_items": uniq[:8],
    }


def sanitize_fb_display_text(text: Optional[str], author_name: Optional[str] = None) -> Optional[str]:
    """
    Cắt phần HTML crawl dính form đăng nhập / footer Facebook ở cuối bài,
    rồi áp dụng lọc caption placeholder.
    """
    if not text or not str(text).strip():
        return text
    t = str(text)
    # Cắt từ khối đăng nhập tiếng Việt / Anh (thường dính khi mbasic trả wall)
    cut_rx = [
        re.compile(r"\n\s*Email hoặc số điện thoại[\s\S]*$", re.I),
        re.compile(r"\n\s*Email or phone number[\s\S]*$", re.I),
        re.compile(r"\n\s*Số di động hoặc email[\s\S]*$", re.I),
        re.compile(r"\n\s*(Mật khẩu|Password)\s*[\r\n]+[^\n]{0,40}[\r\n]+[^\n]{0,20}Đăng nhập[\s\S]*$", re.I),
    ]
    for rx in cut_rx:
        t2 = rx.sub("", t)
        if len(t2) < len(t):
            t = t2
    t = _truncate_fb_comment_tail(t.strip())
    out = _strip_fb_placeholder_caption(t.strip())
    out = _clean_fb_display_noise(out, author_name=author_name)
    out = _extract_fb_caption_core(out, author_name=author_name)
    return out if out else None


def _truncate_fb_comment_tail(text: str) -> str:
    """
    Cắt phần đuôi bị dính từ vùng bình luận/metadata Facebook khi crawl:
    ví dụ: "* 14 giờ", "Xem 1 phản hồi", "Xem tất cả 5 phản hồi", "6/73".
    """
    if not text:
        return ""
    t = text
    # Chuẩn hóa phân tách để dễ nhận diện marker dạng list comment.
    t = re.sub(r"\s+\*\s+", "\n* ", t)
    t = re.sub(
        r"\s+(\*\s*\d+\s*(?:phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b)",
        r"\n\1",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+(Xem\s+(?:tất cả\s*)?\d+\s+phản hồi)\b", r"\n\1", t, flags=re.I)
    t = re.sub(r"\s+(Xem thêm bình luận)\b", r"\n\1", t, flags=re.I)
    t = re.sub(r"\s+(BLV\s+[A-ZÀ-Ỹa-zà-ỹ ]{2,40})\b", r"\n\1", t)
    t = re.sub(r"\s+(\d+/\d+)\s*$", r"\n\1", t)

    # Marker bắt đầu vùng không thuộc caption gốc.
    markers = [
        re.compile(r"^\s*xem\s+(?:tất cả\s*)?\d+\s+phản hồi\b", re.I),
        re.compile(r"^\s*xem thêm bình luận\b", re.I),
        re.compile(r"^\s*viết bình luận\b", re.I),
        re.compile(r"^\s*\*+\s*\d+\s*(?:phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b", re.I),
        re.compile(r"^\s*(?:phù hợp nhất|most relevant|tất cả bình luận|all comments|mới nhất|newest)\b", re.I),
        re.compile(r"^\s*\d+/\d+\s*$", re.I),
    ]

    lines = [ln.strip() for ln in re.split(r"\r?\n+", t) if ln.strip()]
    out: list[str] = []
    for ln in lines:
        low = ln.lower()
        if any(rx.search(low) for rx in markers):
            break
        out.append(ln)
    if not out:
        return text.strip()
    return "\n".join(out).strip()


def _looks_like_fb_time_marker(line: str) -> bool:
    low = line.strip().lower()
    if re.fullmatch(r"\d+\s*(phút|giờ|ngày|tuần|tháng|năm)", low):
        return True
    if re.fullmatch(r"\d+\s*(m|h|d|w|mo|yr)", low):
        return True
    if re.fullmatch(r"\d+\s*giờ", low):
        return True
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?\s+\d{1,2}/\d{1,2}/\d{2,4}", low):
        return True
    return False


def _is_probable_name_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 48:
        return False
    if re.search(r"https?://|[0-9]", s):
        return False
    words = [w for w in s.split() if w]
    if not (1 <= len(words) <= 5):
        return False
    return all(w[:1].isupper() for w in words if w[:1].isalpha())


def _clean_fb_display_noise(text: str, author_name: Optional[str] = None) -> str:
    if not text:
        return ""
    raw_lines = [ln.strip() for ln in re.split(r"\r?\n+", text) if ln.strip()]
    cleaned: list[str] = []

    for idx, line in enumerate(raw_lines):
        low = line.lower().strip(" .!:-")

        if not low:
            continue
        if author_name and low == author_name.strip().lower():
            continue
        if low in _FB_DISPLAY_NOISE_EXACT:
            continue
        if any(k in low for k in _FB_DISPLAY_NOISE_CONTAINS):
            continue
        if _looks_like_fb_time_marker(low):
            continue
        if re.search(r"\bxem\s+(?:tất cả\s*)?\d+\s+phản hồi\b", low):
            continue
        if re.search(r"\bxem thêm bình luận\b", low):
            continue
        if re.fullmatch(r"https?://\S+", line) and not re.search(r"(youtube\.com|youtu\.be)", low):
            continue
        if (
            ("http://" in low or "https://" in low)
            and len(line) > 220
            and re.search(
                r"(utm_source=|utm_medium=|utm_campaign=|fbclid=|gclid=|l\.facebook\.com|lm\.facebook\.com|s\.shopee\.vn)",
                low,
            )
        ):
            # Loại các dòng tracking/link quảng cáo dài để không dính vào nội dung bài (không dùng external.*fbcdn — ảnh bài hay gặp).
            continue
        if "· công khai" in low or "· public" in low:
            continue
        if low.startswith("blv "):
            continue
        if re.fullmatch(r"[A-Z0-9 .:/_-]{35,}", line) and sum(1 for c in line if c.isalpha()) > 20:
            # Chuỗi in hoa dài thường là alt-text / OCR rác
            continue
        # Bỏ dòng tên người nếu kẹp cạnh timestamp (thường là metadata comment bị dính)
        prev_line = raw_lines[idx - 1] if idx > 0 else ""
        next_line = raw_lines[idx + 1] if idx + 1 < len(raw_lines) else ""
        if _is_probable_name_line(line) and (
            _looks_like_fb_time_marker(prev_line) or _looks_like_fb_time_marker(next_line)
        ):
            continue

        if cleaned and cleaned[-1].lower() == line.lower():
            continue
        cleaned.append(line)

    out = "\n".join(cleaned).strip()
    # Trường hợp text bị nát theo từng dòng ngắn, ghép gọn cho dễ đọc
    compact_lines = [ln for ln in out.split("\n") if ln.strip()]
    if compact_lines and len(compact_lines) >= 8:
        short_ratio = sum(1 for ln in compact_lines if len(ln) <= 32) / len(compact_lines)
        if short_ratio >= 0.6:
            out = " ".join(compact_lines)
    return out.strip()


def _extract_fb_caption_core(text: str, author_name: Optional[str] = None) -> str:
    """
    Lấy phần caption cốt lõi: ưu tiên từ headline thật đến trước vùng metadata/link thương hiệu.
    """
    if not text:
        return ""
    lines = [ln.strip() for ln in re.split(r"\r?\n+", text) if ln.strip()]
    if not lines:
        return ""

    def _is_meta_line(s: str) -> bool:
        low = s.lower().strip(" .!:-")
        if not low:
            return True
        if author_name and low == author_name.strip().lower():
            return True
        if low.startswith("blv "):
            return True
        if _looks_like_fb_time_marker(low):
            return True
        if low in _FB_DISPLAY_NOISE_EXACT:
            return True
        if any(k in low for k in _FB_DISPLAY_NOISE_CONTAINS):
            return True
        if re.fullmatch(r"https?://\S+", s) and not re.search(r"(youtube\.com|youtu\.be)", low):
            return True
        if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", low) and not re.search(r"(youtube\.com|youtu\.be)", low):
            return True
        return False

    # Tìm vị trí bắt đầu caption: ưu tiên dòng headline in hoa vừa phải.
    start_idx = 0
    for i, s in enumerate(lines):
        if _is_meta_line(s):
            continue
        letters = [c for c in s if c.isalpha()]
        upper_ratio = (
            sum(1 for c in letters if c.isupper()) / len(letters)
            if letters else 0.0
        )
        if len(s) >= 12 and upper_ratio >= 0.65:
            start_idx = i
            break
        if len(s) >= 20:
            start_idx = i
            break

    core: list[str] = []
    for s in lines[start_idx:]:
        if _is_meta_line(s):
            if core:
                break
            continue
        core.append(s)

    return "\n".join(core).strip()


def _strip_fb_placeholder_caption(text: str) -> str:
    """Bỏ dòng chỉ là mô tả alt ảnh Facebook (không phải caption thật)."""
    if not text:
        return ""
    out: list[str] = []
    for line in text.split("\n"):
        s = line.strip()
        low = s.lstrip("!•- ").lower()
        if not s:
            continue
        if low.startswith("có thể là") and any(
            x in low for x in ("hình", "ảnh", "đen trắng", "một hoặc nhiều người", "video")
        ):
            continue
        if low.startswith("may be an image") or low.startswith("may be a photo") or low.startswith("may be a video"):
            continue
        if _looks_like_encoded_svg_noise(s):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _estimate_fb_image_quality(url: str) -> int:
    """Ước lượng độ nét ảnh từ marker kích thước trong URL."""
    if not url:
        return 0
    for rx in (
        r"[_/](?:p|s)(\d{2,4})x(\d{2,4})\b",
        r"dst-jpg_(\d{2,4})x(\d{2,4})",
    ):
        m = re.search(rx, url, re.I)
        if m:
            try:
                return int(m.group(1)) * int(m.group(2))
            except Exception:
                pass
    return 350_000


def _filter_post_images(urls: list[str]) -> list[str]:
    """
    Giữ ảnh đúng ngữ cảnh bài, loại ảnh preview/link ngoài và ưu tiên ảnh nét.
    """
    if not urls:
        return []
    uniq: list[str] = []
    seen: set[str] = set()
    for u in urls:
        if not u:
            continue
        nu = u.strip()
        low = nu.lower()
        if not nu.startswith("http"):
            continue
        if "safe_image.php" in low or "external.xx.fbcdn.net" in low:
            continue
        # Bỏ ảnh avatar/bìa/icon thường gặp trên FB UI.
        if any(
            sig in low for sig in (
                "/t39.30808-1/",
                "/t39.2365-6/",
                "/t1.30497-1/",
                "profile_pic",
                "profile_s",
                "cover_photo",
                "timeline_cover",
                "static.xx.fbcdn.net",
            )
        ):
            continue
        # Thumbnail nhỏ / crop avatar (s40x40, s80x80, fb50...)
        if re.search(r"(?:_|/)(?:s|p)\d{2,3}x\d{2,3}(?=$|[?&#/_.-])", low):
            continue
        if "stp=cp" in low or "_fb50_" in low:
            continue
        base = nu.split("?")[0]
        if base in seen:
            continue
        seen.add(base)
        uniq.append(nu)
    if not uniq:
        return urls[:1]
    ordered = sorted(uniq, key=_estimate_fb_image_quality, reverse=True)
    if len(ordered) >= 2:
        q0 = _estimate_fb_image_quality(ordered[0])
        q1 = _estimate_fb_image_quality(ordered[1])
        # Nếu ảnh đầu vượt trội, ảnh sau thường là thumbnail mờ hoặc không liên quan
        if q0 >= max(450_000, int(q1 * 2.5)):
            return [ordered[0]]

    # Loại các ảnh rất thấp chất lượng so với ảnh chính (thường là ảnh side/comment)
    if ordered:
        best = _estimate_fb_image_quality(ordered[0])
        threshold = max(120_000, int(best * 0.35))
        strong = [u for u in ordered if _estimate_fb_image_quality(u) >= threshold]
        if strong:
            return strong[:4]
    return ordered[:4]


def _safe_fb_post_id_value(raw: str) -> str:
    """Khớp cột VARCHAR(120), tránh tràn / lệch UPDATE."""
    s = (raw or "").strip()
    return s[:120] if len(s) > 120 else s


def _normalize_post_text_for_dedupe(text: Optional[str]) -> str:
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"[^a-z0-9àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:1500]


def dedupe_monitored_posts_for_page(db: Session, page_id: int) -> int:
    """Gộp bài trùng (cùng khóa canonical URL), giữ bản có id nhỏ nhất."""
    from collections import defaultdict

    posts = (
        db.query(MonitoredPost)
        .filter(MonitoredPost.page_id == page_id)
        .order_by(MonitoredPost.id.asc())
        .all()
    )
    groups: dict[str, list[MonitoredPost]] = defaultdict(list)
    for p in posts:
        k = _canonical_fb_story_key(p.post_url or "")
        if not k:
            k = (p.fb_post_id or "").strip()
        if not k:
            k = _hash_text((p.post_url or "") + str(p.id))
        groups[k].append(p)

    removed = 0
    for _k, grp in groups.items():
        if len(grp) <= 1:
            continue
        keeper = grp[0]
        # Xóa bản trùng trước, flush — tránh hai dòng cùng page_id+fb_post_id khi đổi khóa
        for p in grp[1:]:
            db.delete(p)
            removed += 1
        db.flush()
        canon = _safe_fb_post_id_value(_canonical_fb_story_key(keeper.post_url or ""))
        if canon and (keeper.fb_post_id or "") != canon:
            keeper.fb_post_id = canon
    return removed


def dedupe_monitored_posts_by_content_for_page(db: Session, page_id: int) -> int:
    """
    Gộp các bài trùng nội dung trong cùng page (dù URL khác nhau).
    Giữ bài có id nhỏ nhất, xóa các bản còn lại.
    """
    posts = (
        db.query(MonitoredPost)
        .filter(MonitoredPost.page_id == page_id)
        .order_by(MonitoredPost.id.asc())
        .all()
    )
    seen_norm: dict[str, MonitoredPost] = {}
    removed = 0
    for p in posts:
        norm = _normalize_post_text_for_dedupe(p.content_text)
        if len(norm) < 120:
            continue
        keeper = seen_norm.get(norm)
        if keeper is None:
            seen_norm[norm] = p
            continue
        db.delete(p)
        removed += 1
    return removed


def _content_quality_score(text: str) -> float:
    """Ưu tiên đoạn chữ thật, trừ điểm nếu chỉ có mô tả alt ảnh Facebook."""
    s = (text or "").strip()
    if not s:
        return 0.0
    if _looks_like_encoded_svg_noise(s):
        return 0.0
    low = s.lower()[:280]
    penalty = 0.0
    if "có thể là hình" in low or "may be an image" in low or "may be a photo" in low:
        penalty = 120.0
    elif low.startswith("có thể là") or low.startswith("may be "):
        penalty = 80.0
    return float(len(s)) - penalty


def _looks_like_encoded_svg_noise(text: str) -> bool:
    """Nhận diện chuỗi icon/SVG bị encode lẫn vào markdown thay vì caption thật."""
    s = (text or "").strip()
    if not s:
        return False
    low = s.lower()
    signals = (
        "%3cpath",
        "fill='url\\(%23paint",
        "fill=\"url(%23paint",
        "radial 15251",
        "svg+xml",
        "viewbox",
        "paint1_radial",
        "paint2_radial",
    )
    hits = sum(1 for sig in signals if sig in low)
    encoded_ratio = low.count("%") / max(1, len(low))
    return hits >= 2 or (hits >= 1 and encoded_ratio > 0.03)


def _enrich_post_data_from_pipeline(post_url: str) -> dict[str, Any]:
    """
    Pipeline giống URL Analyzer: Crawl4AI (markdown + raw_html) + parser BL,
    ưu tiên dữ liệu public + fallback Playwright khi có phiên hợp lệ.
    """
    empty: dict[str, Any] = {"content_text": "", "author_name": "", "comments": [], "image_urls": []}
    cap = _target_comment_count()
    timeout = max(60, getattr(settings, "PAGE_MONITOR_CRAWL_TIMEOUT", 90))
    min_want = min(8, cap)
    min_md_chars = _pipeline_min_markdown_chars()
    min_html_chars = _pipeline_min_html_chars()

    base = _sanitize_fb_post_url_for_crawl(unwrap_facebook_tracking_url((post_url or "").strip()))
    if not base.startswith("http"):
        return empty
    try:
        expanded = expand_facebook_share_url(base)
    except Exception:
        expanded = base

    www_url = re.sub(
        r'https?://(mbasic\.|m\.)?facebook\.com',
        "https://www.facebook.com",
        expanded,
    )

    lists_for_merge: list[list[dict[str, Any]]] = []
    parsed_result: dict[str, Any] | None = None
    pipeline_images: list[str] = []
    author_guess = ""

    md = ""
    rh = ""
    for attempt in range(1, _pipeline_retry_attempts() + 1):
        try:
            if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
                mob = crawl_facebook_mobile(expanded, timeout=min(55, int(timeout)))
                md = (mob.get("markdown") or "").strip()
                rh = (mob.get("raw_html") or "").strip()
                title = (mob.get("title") or "").strip()
                data = {
                    "title": title,
                    "markdown": md,
                    "raw_html": rh,
                    "image_urls": [],
                    "is_login_wall": bool(mob.get("is_login_wall")),
                }
                pipeline_images = _filter_post_images([])
            else:
                data = crawl4ai_url(www_url, timeout=timeout, facebook_force_enhanced=True)
                md = (data.get("markdown") or "").strip()
                rh = (data.get("raw_html") or "").strip()
                title = (data.get("title") or "").strip()
                pipeline_images = _filter_post_images(list(data.get("image_urls") or []))
            if title:
                author_guess = re.sub(r"\s*[\|–-]\s*Facebook$", "", title).strip()
                if " - " in author_guess:
                    author_guess = author_guess.split(" - ")[0].strip()
                elif " | " in author_guess:
                    author_guess = author_guess.split(" | ")[0].strip()

            if md:
                lists_for_merge.append(crawl_facebook_comments(md, expanded, limit=cap))
            if rh:
                lists_for_merge.append(crawl_facebook_comments_from_html(rh, expanded, limit=cap))

            if len(md) >= min_md_chars:
                parsed_result = _parse_crawl4ai_post_markdown(md)
                body = (parsed_result.get("content_text") or "").strip()
                if len(body) < min_md_chars or body.lower().startswith("có thể là"):
                    fb_clean = clean_facebook_article_text(md)
                    if len(fb_clean) > len(body):
                        parsed_result["content_text"] = fb_clean

            # Nếu dữ liệu còn quá mỏng thì retry nhẹ trước khi fallback.
            if len(md) < min_md_chars and len(rh) < min_html_chars and attempt < _pipeline_retry_attempts():
                if not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
                    break
                _log_reason(
                    "pipeline_retry_thin_payload",
                    attempt=attempt,
                    md_chars=len(md),
                    raw_html_chars=len(rh),
                    post_url=expanded[:120],
                )
                time.sleep(_pipeline_retry_backoff_seconds(attempt))
                continue
            break
        except Crawl4aiError as e:
            _log_reason("crawl4ai_error", attempt=attempt, error=str(e), post_url=expanded[:120])
            if attempt < _pipeline_retry_attempts():
                time.sleep(_pipeline_retry_backoff_seconds(attempt))
                continue
            break
        except Exception as e:
            _log_reason("crawl4ai_exception", attempt=attempt, error=str(e), post_url=expanded[:120])
            if attempt < _pipeline_retry_attempts():
                time.sleep(_pipeline_retry_backoff_seconds(attempt))
                continue
            break

    merged = merge_facebook_comment_lists(*lists_for_merge) if lists_for_merge else []
    graph_caption = ""
    try:
        from backend.services.facebook_graph_service import is_facebook_graph_configured, try_fetch_comments_and_message_for_post_url

        if is_facebook_graph_configured():
            graph_caption, graph_rows = try_fetch_comments_and_message_for_post_url(www_url, cap=cap)
            if graph_rows:
                merged = merge_facebook_comment_lists(graph_rows, merged)
    except Exception as e:
        logger.info("Graph API enrich skip post=%s: %s", expanded[:100], e)

    if len(merged) < min_want:
        _log_reason(
            "mobile_fallback_disabled",
            current_comments=len(merged),
            want=min_want,
            post_url=expanded[:120],
        )

    # Fallback Playwright DOM:
    # - Bật thủ công qua env FACEBOOK_PLAYWRIGHT_FALLBACK_ENABLED=true
    # - Hoặc tự bật khi đã có cookie/storage state Facebook hợp lệ để giảm hụt BL do login wall.
    playwright_enabled = (
        bool(getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False))
        and bool(getattr(settings, "FACEBOOK_PLAYWRIGHT_CRAWL_ENABLED", False))
        and bool(getattr(settings, "FACEBOOK_PLAYWRIGHT_FALLBACK_ENABLED", False))
    )
    if len(merged) < min_want and playwright_enabled:
        _log_reason(
            "playwright_fallback_start",
            current_comments=len(merged),
            want=min_want,
            post_url=expanded[:120],
        )
        try:
            dom_comments = crawl_facebook_comments_via_playwright(expanded, limit=cap)
            if dom_comments:
                merged = merge_facebook_comment_lists(merged, dom_comments)
                logger.info(
                    "page_monitor: playwright DOM fallback got %s comments (want=%s)",
                    len(dom_comments),
                    min_want,
                )
        except Exception as e:
            _log_reason("playwright_fallback_error", error=str(e), post_url=expanded[:120])
    elif len(merged) < min_want:
        _log_reason(
            "playwright_fallback_disabled",
            current_comments=len(merged),
            want=min_want,
            post_url=expanded[:120],
        )

    out_comments: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for c in merged[:cap]:
        t = (c.get("comment_text") or "").strip()
        uname = (c.get("username") or "").strip()
        key = (t, uname.lower())
        if len(t) < 2 or is_invalid_fb_comment_text(t) or key in seen_keys:
            continue
        seen_keys.add(key)
        out_comments.append({
            "text": t[:2000],
            "username": uname,
            "like_count": int(c.get("like_count") or 0),
            "reply_count": int(c.get("reply_count") or 0),
        })

    content_text = ""
    image_urls: list[str] = []
    author_name = author_guess
    if parsed_result:
        content_text = _strip_fb_placeholder_caption((parsed_result.get("content_text") or "").strip())
        image_urls = _filter_post_images(list(parsed_result.get("image_urls") or []))
        author_name = (parsed_result.get("author_name") or "").strip() or author_name
    if not image_urls and pipeline_images:
        image_urls = pipeline_images
    if graph_caption and len((content_text or "").strip()) < 80:
        content_text = _strip_fb_placeholder_caption(graph_caption.strip())

    return {
        "content_text": content_text[:5000],
        "author_name": author_name,
        "comments": out_comments,
        "image_urls": image_urls[:10],
    }


def crawl_post_content(post_url: str) -> dict[str, Any]:
    """
    Crawl một bài Facebook: gộp mbasic (nhanh) + pipeline Crawl4AI/parser BL (đủ bình luận).
    Trả về {content_text, author_name, comments: [{text, username}], image_urls}.
    """
    if not _page_monitor_facebook_enabled():
        clean_post_url = _sanitize_fb_post_url_for_crawl(post_url)
        return {
            "content_text": f"(Facebook crawl đang tắt) Không trích xuất nội dung từ: {clean_post_url}"[:5000],
            "author_name": "",
            "comments": [],
            "image_urls": [],
        }
    clean_post_url = _sanitize_fb_post_url_for_crawl(post_url)
    mbasic_url = re.sub(
        r'https?://(www\.|web\.|m\.)?facebook\.com',
        "https://mbasic.facebook.com",
        clean_post_url,
    )
    html, _mb_err = _fetch_mbasic_html(mbasic_url, timeout=28)
    mbasic_result: dict[str, Any] | None = _parse_mbasic_post(html) if html else None

    enriched = _enrich_post_data_from_pipeline(clean_post_url)

    candidates: list[str] = [enriched.get("content_text") or ""]
    if mbasic_result:
        candidates.append(mbasic_result.get("content_text") or "")
    content = max(candidates, key=_content_quality_score)
    raw_fallback = (
        (enriched.get("content_text") or "").strip()
        or (((mbasic_result or {}).get("content_text") or "").strip())
    )
    if not (content or "").strip():
        content = raw_fallback

    seen_keys: set[tuple[str, str]] = set()
    merged_comments: list[dict[str, Any]] = []
    for pool in (enriched.get("comments") or [], (mbasic_result or {}).get("comments") or []):
        for c in pool:
            t = (c.get("text") or "").strip()
            uname = (c.get("username") or "").strip()
            key = (t, uname.lower())
            if len(t) < 2 or is_invalid_fb_comment_text(t) or key in seen_keys:
                continue
            seen_keys.add(key)
            merged_comments.append({
                "text": t[:2000],
                "username": uname,
                "like_count": int(c.get("like_count") or 0),
                "reply_count": int(c.get("reply_count") or 0),
            })

    cap = _target_comment_count()
    merged_comments = merged_comments[:cap]

    # Prefer mbasic media of the post itself to avoid comment-side images.
    images = (mbasic_result or {}).get("image_urls") or (enriched.get("image_urls") or [])
    images = _filter_post_images(images)

    author = (enriched.get("author_name") or "").strip() or (mbasic_result or {}).get("author_name") or ""

    logger.info(
        "page_monitor post crawl: %s chars, %s comments (cap=%s)",
        len(content or ""),
        len(merged_comments),
        cap,
    )

    content = sanitize_fb_display_text(content or "", author_name=author) or ""
    if not content.strip():
        content = sanitize_fb_display_text(
            (enriched.get("content_text") or "") or ((mbasic_result or {}).get("content_text") or ""),
            author_name=author,
        ) or ""
    if not content.strip():
        # Fallback cuối: giữ lại text đã làm sạch cơ bản thay vì lưu rỗng.
        base = _strip_fb_placeholder_caption(raw_fallback or "").strip()
        if base and not _looks_like_encoded_svg_noise(base):
            content = base
        else:
            content = f"Nội dung bài viết chưa trích xuất được. Nguồn: {clean_post_url}"

    return {
        "content_text": (content or "")[:5000],
        "author_name": author,
        "comments": merged_comments,
        "image_urls": (images or [])[:10],
    }


def backfill_comments_for_monitored_post(db: Session, post: MonitoredPost) -> int:
    """
    Khi bài đã có nhưng thiếu bình luận, thử crawl lại comment theo URL bài.
    Trả về số bình luận mới đã lưu.
    """
    if not post or not post.post_url:
        return 0
    if (post.platform or "").lower() == "facebook" and not _page_monitor_facebook_enabled():
        post.last_comment_scan_at = datetime.utcnow()
        db.flush()
        return 0
    clean_post_url = _sanitize_fb_post_url_for_crawl(post.post_url)
    if clean_post_url and clean_post_url != (post.post_url or "").strip():
        post.post_url = clean_post_url

    if (post.platform or "").lower() == "youtube":
        from backend.services.youtube_service import extract_video_id, is_youtube_configured

        if not is_youtube_configured():
            post.last_comment_scan_at = datetime.utcnow()
            db.flush()
            return 0
        vid = (post.fb_post_id or "").strip() or extract_video_id(post.post_url or "")
        if not vid:
            post.last_comment_scan_at = datetime.utcnow()
            db.flush()
            return 0
        n_before = db.query(PageComment).filter(PageComment.post_id == post.id).count()
        full_scan = bool(getattr(settings, "YOUTUBE_FULL_SCAN_ENABLED", True))
        cap_yt = (
            int(getattr(settings, "YOUTUBE_MAX_COMMENTS_PER_VIDEO", 5000) or 5000)
            if full_scan
            else _youtube_monitor_comment_target()
        )
        order_yt = _youtube_comment_order()
        details = get_video_details(vid, description_max=8000) or {}
        desc = (details.get("description") or "").strip()
        title = (details.get("title") or "").strip()
        body = desc if desc else title
        raw_rows = get_video_comments(
            vid,
            max_results=cap_yt,
            order=order_yt,
            sentiment_model_key=_SENTIMENT_MODEL_KEY,
        )
        if details:
            if desc and not (post.content_text or "").strip():
                post.content_text = (body or "")[:8000]
            if details.get("view_count") is not None:
                post.view_count = details.get("view_count")
            if details.get("like_count") is not None:
                post.like_count = details.get("like_count")
        _replace_post_comments_from_youtube_rows(
            db,
            post,
            raw_rows,
            body=body or "",
            title=title or "",
            details=details,
        )
        n_after = db.query(PageComment).filter(PageComment.post_id == post.id).count()
        db.flush()
        return max(0, n_after - n_before)

    data = crawl_post_content(clean_post_url or post.post_url)
    raw_comments = data.get("comments") or []
    fresh_content = (data.get("content_text") or "").strip()
    if _is_missing_post_content(post.content_text) and fresh_content:
        post.content_text = fresh_content[:5000]
        if len(fresh_content) > 10:
            s = analyze_sentiment(fresh_content[:512], model_key=_SENTIMENT_MODEL_KEY)
            post.sentiment = s.get("label", post.sentiment or "neutral")
            post.sentiment_score = s.get("score", post.sentiment_score or 0.5)
            em = ml_service.detect_emotion(fresh_content[:512]) if fresh_content else {}
            post.emotion_label = em.get("label") or post.emotion_label
    fresh_author = (data.get("author_name") or "").strip()
    if fresh_author and not (post.author_name or "").strip():
        post.author_name = fresh_author[:255]
    fresh_images = data.get("image_urls") or []
    if fresh_images:
        import json as _json
        _tmp_img = {
            "platform": (post.platform or "facebook"),
            "post_url": post.post_url or "",
            "image_urls": list(fresh_images[:12]),
        }
        finalize_social_post_dict(_tmp_img)
        post.media_items_json = _json.dumps((_tmp_img.get("media_items") or [])[:16], ensure_ascii=False)
        post.image_urls = _json.dumps((_tmp_img.get("image_urls") or fresh_images)[:10], ensure_ascii=False)
    if not raw_comments:
        post.last_comment_scan_at = datetime.utcnow()
        db.flush()
        return 0

    content_for_cmp = (post.content_text or "").strip()
    cap = _target_comment_count()
    existing_keys = {
        _comment_identity_hash((c.comment_text or "").strip(), (c.username or "").strip())
        for c in db.query(PageComment).filter(PageComment.post_id == post.id).all()
        if (c.comment_text or "").strip()
    }
    added = 0
    pos = int(post.positive_count or 0)
    neg = int(post.negative_count or 0)
    neu = int(post.neutral_count or 0)

    for rc in raw_comments[:cap]:
        c_text = (rc.get("text") or "").strip()
        if len(c_text) < 3 or is_invalid_fb_comment_text(c_text):
            continue
        if content_for_cmp and comment_resembles_post_body(c_text, content_for_cmp):
            continue
        uname = (rc.get("username") or "").strip()
        key = _comment_identity_hash(c_text, uname)
        if key in existing_keys:
            continue
        existing_keys.add(key)
        c_hash = key
        c_sentiment = analyze_sentiment(c_text[:512], model_key=_SENTIMENT_MODEL_KEY)
        c_emotion = ml_service.detect_emotion(c_text[:512]) if c_text else {}
        label = c_sentiment.get("label", "neutral")
        if label == "positive":
            pos += 1
        elif label == "negative":
            neg += 1
        else:
            neu += 1
        db.add(
            PageComment(
                post_id=post.id,
                comment_text=c_text[:2000],
                username=uname,
                like_count=max(0, int(rc.get("like_count") or 0)),
                reply_count=max(0, int(rc.get("reply_count") or 0)),
                sentiment=label,
                sentiment_score=c_sentiment.get("score", 0.5),
                emotion_label=c_emotion.get("label"),
                comment_hash=c_hash,
            )
        )
        added += 1

    if added:
        post.positive_count = pos
        post.negative_count = neg
        post.neutral_count = neu
        post.total_comments = pos + neg + neu
        post.ai_summary = _build_comment_trend_summary(pos, neg, neu)
        post.last_comment_scan_at = datetime.utcnow()
        db.flush()
    else:
        post.last_comment_scan_at = datetime.utcnow()
        db.flush()
    return added


def repair_monitored_posts_for_page(
    db: Session,
    page: MonitoredPage,
    *,
    max_posts: int = 30,
    min_comments: int = 50,
) -> dict[str, int]:
    """
    Sửa dữ liệu bài đã có: bổ sung nội dung/bình luận cho bài thiếu chất lượng.
    """
    platform = _detect_monitor_platform(page.url)
    if platform in {"instagram", "tiktok", "youtube"} or page.page_type in {"instagram", "tiktok", "youtube"}:
        hint = (
            "Với YouTube: bấm « Quét ngay » để đồng bộ lại mô tả + bình luận qua YouTube Data API (không dùng repair HTML)."
            if platform == "youtube" or page.page_type == "youtube"
            else "Auto-repair bình luận chi tiết hiện ưu tiên Facebook. Hãy bấm Crawl lại ngay để adapter nền tảng cập nhật bài public mới."
        )
        _set_page_scan_state(
            db,
            page,
            "partial",
            hint,
            found_count=db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count(),
            finished=True,
            commit=True,
        )
        return {"scanned_posts": 0, "repaired_posts": 0, "content_fixed": 0, "new_comments": 0}
    max_posts = max(5, min(120, int(max_posts or 30)))
    min_comments = max(10, min(200, int(min_comments or 50)))
    rows = (
        db.query(MonitoredPost)
        .filter(MonitoredPost.page_id == page.id)
        .order_by(MonitoredPost.created_at.desc(), MonitoredPost.id.desc())
        .limit(max_posts)
        .all()
    )
    repaired_posts = 0
    total_new_comments = 0
    content_fixed = 0
    for post in rows:
        before_missing = _is_missing_post_content(post.content_text)
        before_comments = int(post.total_comments or 0)
        need_repair = before_missing or before_comments < min_comments
        if not need_repair:
            continue
        added = 0
        try:
            added = backfill_comments_for_monitored_post(db, post)
        except Exception as e:
            logger.info("repair post failed page_id=%s post_id=%s: %s", page.id, post.id, e)
            continue
        after_missing = _is_missing_post_content(post.content_text)
        if before_missing and not after_missing:
            content_fixed += 1
        if added > 0 or (before_missing and not after_missing):
            repaired_posts += 1
        total_new_comments += max(0, int(added))

    page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
    page.last_scanned_at = datetime.utcnow()
    db.commit()
    return {
        "scanned_posts": len(rows),
        "repaired_posts": repaired_posts,
        "content_fixed": content_fixed,
        "new_comments": total_new_comments,
    }


def _parse_mbasic_post(html: str) -> dict[str, Any]:
    """Parse post content and comments from mbasic HTML."""
    text = _strip_html(html)
    author_name = _extract_page_name(html) or ""
    comments = _extract_mbasic_comments(html)

    # Chỉ lấy ảnh ở phần trên vùng comment để tránh hút ảnh từ bình luận.
    upper_html = html
    cut_points = []
    for marker in (
        'data-sigil="comment-body"',
        'id="ufi_',
        'xem thêm bình luận',
        'view more comments',
    ):
        idx = html.lower().find(marker.lower())
        if idx > 0:
            cut_points.append(idx)
    if cut_points:
        upper_html = html[: min(cut_points)]

    # Extract images from post area (mbasic HTML, scontent CDN URLs)
    image_urls = []
    seen_img: set[str] = set()
    for m in re.finditer(r'src="(https?://(?:scontent|external)[^"]+\.(?:jpg|jpeg|png|webp)[^"]*)"', upper_html):
        url = m.group(1)
        base = url.split('?')[0]
        if base not in seen_img and not re.search(r'_s\d{2,4}x\d{2,4}', url):
            seen_img.add(base)
            image_urls.append(url)

    content_lines = []
    for line in text.split('\n'):
        stripped = line.strip()
        if len(stripped) < 5:
            continue
        low = stripped.lower()
        # Dừng khi đã tới vùng bình luận/tương tác để tránh trộn comment vào nội dung bài.
        if re.match(r"^\*+\s*\d+\s*(phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b", low):
            break
        if re.match(r"^(xem\s+(tất cả\s*)?\d+\s+phản hồi|xem thêm bình luận|viết bình luận)\b", low):
            break
        if re.match(r"^(phù hợp nhất|most relevant|tất cả bình luận|all comments|mới nhất|newest)\b", low):
            break
        noise_words = [
            "thích", "bình luận", "chia sẻ", "đăng nhập", "tạo tài khoản",
            "viết bình luận", "xem thêm bình luận", "like", "comment", "share",
            "trả lời", "xem bản đầy đủ", "full story", "write a comment",
            "tác giả", "công khai", "xem thêm", "xem thêm trên facebook",
            "tài khoản đã xác minh",
        ]
        if any(low == nw for nw in noise_words):
            continue
        if _looks_like_fb_time_marker(low):
            continue
        if re.fullmatch(r"https?://\S+", stripped):
            continue
        if low.startswith("có thể là ") or low.startswith("may be an image") or low.startswith("may be a "):
            continue
        content_lines.append(stripped)

    content_text = sanitize_fb_display_text('\n'.join(content_lines[:120])) or ""
    return {
        "content_text": content_text[:5000],
        "author_name": author_name,
        "comments": comments,
        "image_urls": _filter_post_images(image_urls),
    }


# --- Markdown cleaning patterns ---
_IMG_DATA_URI = re.compile(r'!\[[^\]]*\]\(data:image/[^)]+\)')
_IMG_STATIC_FB = re.compile(r'!\[[^\]]*\]\(https?://static\.xx\.fbcdn[^)]+\)')
_IMG_EMOJI = re.compile(r'!\[[^\]]*\]\(https?://static\.xx\.fbcdn\.net/images/emoji[^)]+\)')
_IMG_CONTENT = re.compile(
    r'!\[(?P<alt>[^\]]*)\]\((?P<url>https?://(?:scontent|external)[^)]+\.(?:jpg|jpeg|png|webp)[^)]*)\)'
)
_MD_LINK = re.compile(r'\[([^\]]*)\]\([^)]+\)')
_NOISE_EXACT = {
    "thích", "bình luận", "chia sẻ", "like", "comment", "share",
    "trả lời", "reply", "xem thêm", "see more", "xem bản dịch",
    "see translation", "đang theo dõi", "nhắn tin", "tìm kiếm",
    "viết bình luận...", "bộ lọc", "tất cả cảm xúc:",
    "xem thêm bình luận", "view more comments",
    "phù hợp nhất", "most relevant", "newest", "mới nhất",
    "đã chia sẻ với công khai",
    "hiển thị bình luận của bạn bè và những bình luận có nhiều lượt tương tác nhất trước tiên.",
    "hiển thị tất cả bình luận, mới nhất trước tiên.",
}
_NOISE_PREFIX = [
    "![](data:", "[![", "[ [", "[](https://www.facebook.com/)",
    "[](https://www.facebook.com/watch", "[](https://www.facebook.com/marketplace",
    "[](https://www.facebook.com/groups", "[](https://www.facebook.com/gaming",
]
_NAV_SECTIONS = {"## chi tiết", "## liên kết", "## đáng chú ý"}
_COMMENT_SIGNALS = [
    "bình luận", " comments", "xem thêm bình luận", "view more comments",
    "viết bình luận",
    "hiển thị bình luận của bạn bè",
    "hiển thị tất cả bình luận",
]


def _clean_md_line(line: str) -> str:
    """Remove markdown formatting, return plain text."""
    line = _IMG_DATA_URI.sub('', line)
    line = _IMG_STATIC_FB.sub('', line)
    line = _IMG_EMOJI.sub('', line)
    line = _MD_LINK.sub(r'\1', line)
    line = re.sub(r'\*\*([^*]+)\*\*', r'\1', line)
    line = re.sub(r'#{1,6}\s*', '', line)
    return line.strip()


def _extract_content_images(markdown: str) -> list[str]:
    """Extract real content image URLs (scontent CDN), skip icons/SVGs."""
    images: list[str] = []
    seen: set[str] = set()
    for m in _IMG_CONTENT.finditer(markdown):
        url = m.group("url")
        # Skip thumbnail variants (s40x40, s320x320, ...)
        if re.search(r'_s\d{2,4}x\d{2,4}', url):
            continue
        # Normalize: strip query params for dedup but keep full URL
        base = url.split('?')[0]
        if base in seen:
            continue
        seen.add(base)
        images.append(url)
    return images


def _parse_crawl4ai_post_markdown(markdown: str) -> dict[str, Any]:
    """
    Parse Crawl4AI markdown of a Facebook post into clean structured data.
    Returns {content_text, author_name, comments, image_urls}.
    """
    image_urls: list[str] = []
    seen_img: set[str] = set()

    lines = markdown.split('\n')
    content_lines: list[str] = []
    comments: list[dict[str, str]] = []
    seen_comments: set[str] = set()

    # State machine
    phase = "nav"  # nav -> content -> reactions -> comments
    author_name = ""
    current_comment_author = ""
    skip_until_content = True

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue

        low = stripped.lower()
        # Ảnh nội dung cần thu thập ở mọi phase (nhiều post không có caption dài).
        for m in _IMG_CONTENT.finditer(raw_line):
            url = m.group("url")
            if re.search(r'_s\d{2,4}x\d{2,4}', url):
                continue
            base = url.split("?")[0]
            if base not in seen_img:
                seen_img.add(base)
                image_urls.append(url)

        # Skip inline images / SVG data URIs
        if any(low.startswith(p) for p in _NOISE_PREFIX):
            continue
        if low.startswith('![](data:'):
            continue

        # --- Phase: NAV (skip navigation, page header) ---
        if phase == "nav":
            if any(sig in low for sig in _COMMENT_SIGNALS):
                phase = "comments"
                continue
            # Detect the start of real post content
            # Posts usually start after "Đã chia sẻ với Công khai" or author name
            if "đã chia sẻ với" in low or "shared with" in low:
                phase = "content"
                continue
            # Check for actual post text: long line that isn't a link/heading
            clean = _clean_md_line(stripped)
            if (
                len(clean) > 24
                and not clean.startswith('[')
                and not clean.startswith('#')
                and 'người theo dõi' not in low
                and 'đang theo dõi' not in low
                and not any(sig in clean.lower() for sig in _COMMENT_SIGNALS)
            ):
                phase = "content"
                content_lines.append(clean)
            continue

        # --- Phase: CONTENT (post body) ---
        if phase == "content":
            # Detect end of content → reactions/buttons
            if low in _NOISE_EXACT:
                continue
            if any(sig in low for sig in _COMMENT_SIGNALS):
                phase = "comments"
                continue
            if re.match(r"^\*+\s*\d+\s*(phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b", low):
                phase = "comments"
                continue
            if re.match(r"^(phù hợp nhất|most relevant|tất cả bình luận|all comments|mới nhất|newest)\b", low):
                phase = "comments"
                continue
            if re.match(r'^[\d,.]+[KkMm]?\s*$', stripped):
                continue
            # "590 590" or "41 bình luận" or "5 lượt chia sẻ"
            if re.match(r'^\d[\d,.]*\s+(bình luận|lượt chia sẻ|comments?|shares?)', low):
                phase = "reactions"
                continue
            # "Tất cả cảm xúc:" signals reaction section
            if "tất cả cảm xúc" in low or "all reactions" in low:
                phase = "reactions"
                continue

            clean = _clean_md_line(stripped)
            if not clean or len(clean) < 2:
                continue
            if clean.lower() in _NOISE_EXACT:
                continue
            # Skip image alt text that leaked through
            if clean.startswith("Có thể là"):
                continue
            content_lines.append(clean)
            continue

        # --- Phase: REACTIONS (skip like/comment/share buttons) ---
        if phase == "reactions":
            if low in _NOISE_EXACT:
                continue
            if any(sig in low for sig in _COMMENT_SIGNALS):
                phase = "comments"
                continue
            # Any substantial text after reactions = comment section
            clean = _clean_md_line(stripped)
            if len(clean) > 10 and not clean.lower() in _NOISE_EXACT:
                phase = "comments"
                # Fall through to comment parsing below

        # --- Phase: COMMENTS ---
        if phase == "comments":
            clean = _clean_md_line(stripped)
            if not clean or len(clean) < 2:
                continue

            low_clean = clean.lower()
            if low_clean in _NOISE_EXACT:
                continue
            # Skip time indicators: "2 phút", "1 giờ", etc.
            if re.match(r'^\d+\s*(phút|giờ|ngày|tuần|tháng|năm|h|m|d|w|mo|yr)(\s+ago)?$', low_clean):
                continue
            if low_clean in ("trả lời", "reply", "xem bản dịch", "see translation"):
                continue
            # Skip reaction count lines
            if re.match(r'^\d[\d,.]*$', clean):
                continue
            # Author detection: short name (typically < 40 chars), possibly a link
            name_match = re.match(r'^\[([^\]]{2,40})\]\(https?://www\.facebook\.com/[^)]*comment_id[^)]*\)', stripped)
            if name_match:
                current_comment_author = name_match.group(1).strip()
                continue
            # Also catch plain bold names
            bold_name = re.match(r'^\*\*([^*]{2,40})\*\*$', stripped)
            if bold_name:
                current_comment_author = bold_name.group(1).strip()
                continue
            # Name as simple link
            simple_link_name = re.match(r'^\[([^\]]{2,40})\]\(https?://www\.facebook\.com/[^)]+\)$', stripped)
            if simple_link_name and len(clean) < 45:
                current_comment_author = simple_link_name.group(1).strip()
                continue

            # This line is actual comment text
            if len(clean) >= 5 and clean not in seen_comments:
                if clean.startswith("Có thể là"):
                    continue
                seen_comments.add(clean)
                comments.append({
                    "text": clean[:2000],
                    "username": current_comment_author or "",
                })
                current_comment_author = ""

    content_text = '\n'.join(content_lines[:100])

    return {
        "content_text": content_text[:5000],
        "author_name": author_name,
        "comments": comments[: _target_comment_count()],
        "image_urls": _filter_post_images(image_urls),
    }


def _extract_mbasic_comments(html: str) -> list[dict[str, str]]:
    """Extract comments from mbasic.facebook.com HTML."""
    comments: list[dict[str, str]] = []
    seen: set[str] = set()

    pattern = re.compile(
        r'<h3[^>]*>\s*<a[^>]*>([^<]{2,60})</a>\s*</h3>'
        r'.*?'
        r'data-sigil="comment-body"[^>]*>(.*?)</div>',
        re.S | re.I,
    )
    for m in pattern.finditer(html):
        username = _strip_html(m.group(1)).strip()
        text = _strip_html(m.group(2)).strip()
        if len(text) < 3 or text in seen:
            continue
        seen.add(text)
        comments.append({"text": text, "username": username})

    # Fallback: simpler comment-body pattern
    if not comments:
        pattern2 = re.compile(r'data-sigil="comment-body"[^>]*>(.*?)</div>', re.S | re.I)
        for m in pattern2.finditer(html):
            text = _strip_html(m.group(1)).strip()
            if len(text) < 3 or text in seen:
                continue
            seen.add(text)
            comments.append({"text": text, "username": ""})

    _cap = _target_comment_count()
    return comments[:_cap]


# ---------------------------------------------------------------------------
# High-level service functions
# ---------------------------------------------------------------------------

def _crawl_page_name(slug: str) -> str:
    """Try multiple methods to get the page name."""
    # Method 1: mbasic.facebook.com (with old UA)
    mbasic_html, _mb_err = _fetch_mbasic_html(_to_mbasic_url(slug))
    if mbasic_html:
        name = _extract_page_name(mbasic_html)
        if name:
            return name

    # Method 2: m.facebook.com / www (different UA, sometimes works better)
    for variant_url in [f"https://m.facebook.com/{slug}", f"https://www.facebook.com/{slug}"]:
        try:
            headers = {
                "User-Agent": _MOBILE_UA,
                "Accept": "text/html,*/*",
                "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
            }
            resp = requests.get(variant_url, headers=headers, timeout=15, allow_redirects=False)
            # Follow redirects manually, skip intent:// / fb:// schemes
            hops = 5
            while resp.is_redirect and hops > 0:
                loc = resp.headers.get("Location", "")
                if not loc.startswith("http"):
                    break
                resp = requests.get(loc, headers=headers, timeout=15, allow_redirects=False)
                hops -= 1
            if resp.status_code == 200 and len(resp.text) > 500:
                name = _extract_page_name(resp.text)
                if name:
                    logger.info(f"Got page name '{name}' from {variant_url}")
                    return name
        except Exception:
            continue

    # Method 3: Crawl4AI as final fallback
    meta = _crawl_page_meta_via_crawl4ai(slug)
    if meta.get("name"):
        logger.info("Got page name '%s' via Crawl4AI", meta["name"])
        return meta["name"]

    return ""


def add_page(db: Session, user_id: int, url: str, page_type: str = "auto",
             interval_minutes: int = 3, retention_days: int = 30) -> MonitoredPage:
    """
    Add a new page to monitor.
    Important: keep this path fast/non-blocking for UI.
    Heavy network crawl (Crawl4AI/Facebook verification wall) is deferred to background scan.
    """
    platform = _detect_monitor_platform(url)
    if platform == "facebook":
        normalized = _normalize_fb_url(url)
        slug = _extract_page_slug(url)
    elif platform == "youtube":
        vid = extract_video_id(url)
        if vid:
            normalized = normalize_youtube_video_watch_url(vid)
            slug = f"video:{vid}"
        else:
            normalized = _normalize_social_url(url)
            slug = _extract_youtube_channel_slug(url)
    elif platform == "reddit":
        normalized = normalize_reddit_sub_url(url)
        slug = extract_subreddit_name(url)
    else:
        normalized = _normalize_social_url(url)
        slug = _extract_public_social_slug(url)
    requested_type = (page_type or "auto").strip().lower()

    if platform == "facebook" and requested_type in {"instagram", "tiktok", "youtube", "reddit"}:
        raise ValueError(
            "Nền tảng đã chọn không khớp URL. Hãy chọn Facebook hoặc nhập đúng URL Instagram/TikTok."
        )
    if platform in {"instagram", "tiktok"} and requested_type not in {"auto", platform}:
        raise ValueError(f"Nền tảng đã chọn không khớp URL. URL này thuộc {platform.title()}.")
    if platform == "reddit" and requested_type not in {"auto", "reddit"}:
        raise ValueError("Nền tảng đã chọn không khớp URL. URL này là subreddit Reddit — chọn Reddit hoặc Auto.")
    if platform == "reddit" and not slug:
        raise ValueError(
            "URL Reddit không hợp lệ. Dùng dạng https://www.reddit.com/r/TenSubreddit (sub công khai, không phải thread)."
        )
    if platform == "youtube" and requested_type not in {"auto", "youtube"}:
        raise ValueError("Nền tảng đã chọn không khớp URL. URL này là kênh YouTube — chọn YouTube hoặc Auto.")
    if platform == "youtube" and not slug:
        raise ValueError(
            "URL YouTube không hợp lệ. Dùng URL kênh (youtube.com/@ten, /channel/UC…) hoặc URL một video (/watch, shorts, youtu.be)."
        )

    if not slug:
        raise ValueError(
            "Không thể nhận diện nguồn mạng xã hội từ URL này. "
            "Hãy dùng link Facebook/Instagram/TikTok như hướng dẫn trên form. "
            "YouTube: dùng trang « YouTube » (/listen-youtube)."
        )

    existing = db.query(MonitoredPage).filter(
        MonitoredPage.user_id == user_id,
        MonitoredPage.normalized_url == normalized,
    ).first()
    if existing:
        raise ValueError(f"Bạn đã thêm trang này rồi: {existing.name}")

    detected_type = (
        platform
        if platform in {"instagram", "tiktok", "youtube", "reddit"}
        else (requested_type if requested_type != "auto" else _detect_page_type(url))
    )

    # Fast-add: không crawl network trong request tạo nguồn để tránh frontend timeout.
    # Tên/ảnh thật sẽ được tự sửa trong background scan.
    name = _fallback_social_name_from_url(url, platform)
    avatar_url = ""
    logger.info("Fast add page: slug='%s', name='%s'", slug, name)

    page = MonitoredPage(
        user_id=user_id,
        name=name,
        url=url.strip(),
        normalized_url=normalized,
        page_type=detected_type,
        avatar_url=avatar_url or None,
        description="",
        monitor_interval_minutes=max(2, min(30, int(interval_minutes or _default_monitor_interval_minutes()))),
        max_posts_per_scan=_target_post_count(),
        retention_days=max(7, min(90, retention_days)),
        scan_status="pending",
        scan_message="Đang tạo bộ dữ liệu minh họa (demo) cho nguồn này — không crawl Facebook/Instagram/TikTok thật.",
        scan_found_count=0,
        health_status="crawling",
        is_active=True,
    )
    db.add(page)
    db.commit()
    db.refresh(page)
    logger.info(f"Added monitored page: {name} ({detected_type}) id={page.id}")

    if should_seed_social_demo(platform):
        try:
            from backend.services.social_demo_seed import seed_demo_for_page

            seed_demo_for_page(db, page)
            db.commit()
            db.refresh(page)
        except Exception as dem_exc:
            logger.warning("seed_demo_for_page thất bại page_id=%s: %s", page.id, dem_exc)
            try:
                db.rollback()
            except Exception:
                pass
            try:
                db.refresh(page)
            except Exception:
                pass

    # Quét lần đầu chạy nền (API /monitor/pages) để tránh timeout do Crawl4AI từng bài.
    return page


def _scan_public_social_profile(
    db: Session,
    page: MonitoredPage,
    platform: str,
    scan_deadline: float | None = None,
    quick_mode: bool = False,
) -> list[MonitoredPost]:
    """Best-effort crawl for public Instagram/TikTok pages via Crawl4AI."""
    if scan_deadline is not None and time.monotonic() > scan_deadline:
        _set_page_scan_state(
            db,
            page,
            "failed",
            "Hết thời gian quét trước khi truy cập được nguồn public.",
            finished=True,
            commit=True,
        )
        return []

    try:
        return _scan_public_social_profile_inner(db, page, platform, scan_deadline, quick_mode=quick_mode)
    except Exception as exc:
        logger.exception(
            "social profile crawl fatal page_id=%s platform=%s",
            getattr(page, "id", None),
            platform,
        )
        try:
            db.rollback()
        except Exception:
            pass
        pg = db.query(MonitoredPage).filter(MonitoredPage.id == page.id).first()
        if pg:
            _set_page_scan_state(
                db,
                pg,
                "failed",
                f"Lỗi không mong đợi khi crawl {platform}: {exc}"[:900],
                finished=True,
                commit=True,
            )
        return []


def _scan_public_social_profile_inner(
    db: Session,
    page: MonitoredPage,
    platform: str,
    scan_deadline: float | None = None,
    *,
    quick_mode: bool = False,
) -> list[MonitoredPost]:
    """Inner implementation for IG/TikTok crawl (exceptions propagate to wrapper)."""
    url = _normalize_social_url(page.url)
    crawl_timeout = min(260, max(90, _remaining_budget_seconds(scan_deadline, 260)))
    try:
        data = crawl4ai_url(url, timeout=crawl_timeout)
    except Exception as e:
        logger.warning("Best-effort %s crawl failed page_id=%s: %s", platform, page.id, e)
        _set_page_scan_state(
            db,
            page,
            "failed",
            f"Không truy cập được nguồn {platform}. Nguồn có thể private, bị chặn hoặc Crawl4AI timeout.",
            found_count=0,
            finished=True,
            commit=True,
        )
        return []

    markdown = data.get("markdown") or data.get("content") or data.get("html") or ""
    raw_html = data.get("raw_html") or ""
    debug: dict[str, Any] = {
        "platform": platform,
        "markdown_chars": len(markdown or ""),
        "raw_html_chars": len(raw_html or ""),
    }
    _extract_limit = min(18, _max_saved_posts_per_source()) if quick_mode else _max_saved_posts_per_source()
    extracted_posts = extract_social_posts_from_crawl(
        platform=platform,
        source_url=url,
        markdown=markdown,
        raw_html=raw_html,
        limit=_extract_limit,
        debug=debug,
    )
    try:
        import pathlib
        safe_platform = re.sub(r"[^a-z0-9_-]+", "_", platform.lower())
        pathlib.Path(f"debug_social_{safe_platform}_{page.id}.md").write_text((markdown or "")[:120000], encoding="utf-8")
        pathlib.Path(f"debug_social_{safe_platform}_{page.id}.html").write_text((raw_html or "")[:160000], encoding="utf-8")
    except Exception:
        pass
    if not extracted_posts and (
        scan_deadline is None or (scan_deadline is not None and time.monotonic() + 80 < scan_deadline)
    ):
        try:
            logger.info("%s crawl retry page_id=%s debug=%s", platform, page.id, debug)
            retry_url = url if url.endswith("/") else f"{url}/"
            retry_timeout = min(200, max(60, _remaining_budget_seconds(scan_deadline, 200)))
            retry_data = crawl4ai_url(retry_url, timeout=retry_timeout)
            retry_markdown = retry_data.get("markdown") or retry_data.get("content") or retry_data.get("html") or ""
            retry_html = retry_data.get("raw_html") or ""
            retry_debug: dict[str, Any] = {
                "platform": platform,
                "markdown_chars": len(retry_markdown or ""),
                "raw_html_chars": len(retry_html or ""),
                "retry": True,
            }
            extracted_posts = extract_social_posts_from_crawl(
                platform=platform,
                source_url=retry_url,
                markdown=retry_markdown,
                raw_html=retry_html,
                limit=_extract_limit,
                debug=retry_debug,
            )
            if extracted_posts:
                markdown, raw_html, debug = retry_markdown, retry_html, retry_debug
        except Exception as exc_retry:
            logger.info("%s crawl retry failed page_id=%s: %s", platform, page.id, exc_retry)
    if not extracted_posts:
        lower_blob = f"{markdown}\n{raw_html}".lower()
        if platform == "tiktok" and any(x in lower_blob for x in ("follower", "following", "likes", "avatar", "uniqueid")):
            message = (
                "Đã nhận diện được metadata TikTok profile nhưng chưa lấy được danh sách video. "
                "TikTok có thể đang lazy-load/chặn danh sách video; hãy thử URL video trực tiếp hoặc cập nhật session/proxy."
            )
            status = "partial"
            error_code = "profile_metadata_only"
            health = "degraded"
        elif platform == "instagram" and any(x in lower_blob for x in ("login", "đăng nhập", "challenge", "checkpoint")):
            message = "Instagram trả trang đăng nhập/challenge nên chưa lấy được bài public. Hãy thử nguồn public khác hoặc cập nhật session."
            status = "failed"
            error_code = "login_required"
            health = "needs_cookie"
        else:
            message = f"Truy cập được nguồn {platform} nhưng parser không nhận dạng được bài/video public có nội dung/media đủ ý nghĩa."
            status = "failed"
            error_code = "parser_failed"
            health = "degraded"
        logger.info("%s extractor found no posts page_id=%s debug=%s", platform, page.id, debug)
        page.last_scanned_at = datetime.utcnow()
        _set_page_scan_state(
            db,
            page,
            status,
            message,
            found_count=0,
            finished=True,
            error_code=error_code,
            health_status=health,
            commit=True,
        )
        return []

    import json as _json

    saved: list[MonitoredPost] = []
    updated = 0
    for item in extracted_posts[:_extract_limit]:
        content = (item.get("content_text") or "").strip()
        media = item.get("image_urls") or []
        post_url = (item.get("post_url") or url).strip()
        post_key = (item.get("post_id") or hashlib.sha256(f"{platform}|{post_url}".encode("utf-8")).hexdigest()[:32])[:120]
        if not content and not media and not post_url:
            logger.info("%s skip empty item page_id=%s item=%s", platform, page.id, {k: item.get(k) for k in ("post_id", "post_url")})
            continue
        media_list = media if isinstance(media, list) else []
        if not _social_post_item_has_signal(content, media_list, post_url, url, platform):
            logger.info("%s skip profile/noise item page_id=%s url=%s", platform, page.id, (post_url or "")[:140])
            continue

        post = db.query(MonitoredPost).filter(
            MonitoredPost.page_id == page.id,
            MonitoredPost.fb_post_id == post_key,
        ).first()
        is_new = post is None
        if is_new:
            post = MonitoredPost(page_id=page.id, post_url=post_url, fb_post_id=post_key)
            db.add(post)
        post.platform = platform
        post.post_url = post_url
        post.content_text = content[:5000] if content else post.content_text
        mi = item.get("media_items") if isinstance(item.get("media_items"), list) else []
        if not mi and media:
            _tmp = {"platform": platform, "post_url": post_url, "image_urls": media}
            finalize_social_post_dict(_tmp)
            mi = _tmp.get("media_items") or []
        post.media_items_json = _json.dumps(mi[:16], ensure_ascii=False) if mi else post.media_items_json
        flat_imgs = [x["url"] for x in mi if x.get("type") in ("image", "thumbnail")] if mi else media[:8]
        post.image_urls = _json.dumps(flat_imgs[:10], ensure_ascii=False) if flat_imgs else post.image_urls
        post.author_name = item.get("author_name") or page.name
        post.like_count = item.get("like_count")
        post.share_count = item.get("share_count")
        post.view_count = item.get("view_count")
        sentiment_data = analyze_sentiment((post.content_text or post.post_url)[:512], model_key=_SENTIMENT_MODEL_KEY)
        emotion_data = ml_service.detect_emotion((post.content_text or "")[:512]) if post.content_text else {}
        post.sentiment = sentiment_data.get("label", "neutral")
        post.sentiment_score = sentiment_data.get("score", 0.5)
        post.emotion_label = emotion_data.get("label")
        db.flush()

        if is_new:
            pos = neg = neu = 0
            seen: set[str] = set()
            for c in item.get("comments") or []:
                text = (c.get("comment_text") or "").strip()
                if len(text) < 3:
                    continue
                username = (c.get("username") or "").strip()
                c_hash = _comment_identity_hash(text, username)
                if c_hash in seen:
                    continue
                seen.add(c_hash)
                label = c.get("sentiment") or "neutral"
                if label == "positive":
                    pos += 1
                elif label == "negative":
                    neg += 1
                else:
                    neu += 1
                db.add(PageComment(
                    post_id=post.id,
                    comment_text=text[:2000],
                    username=username,
                    like_count=max(0, int(c.get("like_count") or 0)),
                    reply_count=max(0, int(c.get("reply_count") or 0)),
                    sentiment=label,
                    sentiment_score=c.get("sentiment_score") or 0.5,
                    emotion_label=None,
                    comment_hash=c_hash,
                ))
            reported_comments = max(0, int(item.get("comment_count") or 0))
            post.total_comments = max(pos + neg + neu, reported_comments)
            post.positive_count = pos
            post.negative_count = neg
            post.neutral_count = max(neu, post.total_comments - pos - neg)
        else:
            updated += 1

        total = max(1, post.total_comments or 0)
        neg_ratio = (post.negative_count or 0) / total
        risk = score_content_risk(
            sentiment=post.sentiment,
            negative_ratio=neg_ratio,
            comment_count=post.total_comments or 0,
            share_count=post.share_count or 0,
            reaction_count=post.like_count or 0,
            text=post.content_text or "",
        )
        post.risk_score = risk["score"]
        post.risk_level = risk["level"]
        post.ai_summary = _build_comment_trend_summary(post.positive_count or 0, post.negative_count or 0, post.neutral_count or 0)
        if risk.get("reasons"):
            post.ai_summary = f"{post.ai_summary} Lý do rủi ro: {'; '.join(risk['reasons'][:2])}."
        post.last_comment_scan_at = datetime.utcnow()
        if is_new:
            saved.append(post)
            if quick_mode and saved:
                page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
                page.latest_posts_count = page.total_posts
                page.last_scanned_at = datetime.utcnow()
                cleanup_old_data(db, page, max_posts=_max_saved_posts_per_source(), commit=False)
                _set_page_scan_state(
                    db,
                    page,
                    "success",
                    f"Đã lấy được ít nhất 1 bài/video từ {platform} (ưu tiên first-run). Lần crawl đầy đủ sẽ chạy sau.",
                    found_count=len(saved),
                    finished=True,
                    commit=False,
                )
                db.commit()
                logger.info(
                    "[first_run] social_quick_saved page_id=%s platform=%s items_saved=%s extract_candidates=%s",
                    page.id,
                    platform,
                    len(saved),
                    len(extracted_posts),
                )
                return saved

    page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
    page.latest_posts_count = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
    page.last_scanned_at = datetime.utcnow()
    cleanup_old_data(db, page, max_posts=_max_saved_posts_per_source(), commit=False)
    status = "success" if saved else "partial"
    message = (
        f"Đã crawl {platform}: phát hiện {len(extracted_posts)} bài/video, lưu {len(saved)} bài mới, cập nhật {updated} bài cũ."
        if saved or updated
        else f"Truy cập được {platform} nhưng chưa có bài mới đủ nội dung/media để lưu."
    )
    if platform in {"instagram", "tiktok"}:
        total_comments = sum(int(item.get("comment_count") or len(item.get("comments") or [])) for item in extracted_posts)
        if total_comments <= sum(len(item.get("comments") or []) for item in extracted_posts):
            message += " Comments lấy được theo mức public hiển thị; nếu nền tảng ẩn comments, dữ liệu có thể chỉ là một phần."
    _set_page_scan_state(db, page, status, message, found_count=len(saved), finished=True)
    db.commit()
    logger.info("Best-effort %s crawl saved page_id=%s detected=%s new=%s updated=%s debug=%s", platform, page.id, len(extracted_posts), len(saved), updated, debug)
    return saved


def _scan_reddit_subreddit(
    db: Session,
    page: MonitoredPage,
    scan_deadline: float | None,
    *,
    quick_mode: bool,
) -> list[MonitoredPost]:
    """Lấy bài + BL qua Reddit OAuth2 (application-only), không scrape HTML."""
    page_id = int(page.id)
    page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if not page:
        return []

    _set_page_scan_state(
        db,
        page,
        "scanning",
        "Đang kết nối Reddit OAuth (application-only, read public)...",
        found_count=0,
        started=True,
        commit=True,
    )

    if not is_reddit_configured():
        _set_page_scan_state(
            db,
            page,
            "failed",
            "Thiếu REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET hoặc REDDIT_USER_AGENT. Thêm vào backend/.env — xem README_ENV.md.",
            finished=True,
            error_code="reddit_credentials_missing",
            health_status="invalid_url",
            commit=True,
        )
        return []

    if not is_reddit_subreddit_url(page.url):
        _set_page_scan_state(
            db,
            page,
            "failed",
            "URL không phải subreddit hợp lệ. Dùng https://www.reddit.com/r/TenSub (không dùng link thread đơn lẻ).",
            finished=True,
            error_code="invalid_url",
            health_status="invalid_url",
            commit=True,
        )
        return []

    sub = extract_subreddit_name(page.url)
    if not sub:
        _set_page_scan_state(
            db,
            page,
            "failed",
            "Không trích xuất được tên subreddit từ URL.",
            finished=True,
            error_code="invalid_url",
            health_status="invalid_url",
            commit=True,
        )
        return []

    _set_page_scan_state(db, page, "discovering", f"Đang lấy bài mới từ r/{sub} qua API...", commit=True)

    max_posts = min(int(page.max_posts_per_scan or 12), 6 if quick_mode else 15)
    if scan_deadline is not None:
        max_posts = min(max_posts, 12)

    posts = fetch_subreddit_posts(sub, limit=max_posts, sort="new")
    if not posts:
        _set_page_scan_state(
            db,
            page,
            "partial",
            "Không có bài public hoặc sub private / API từ chối (403). Kiểm tra sub công khai và credential Reddit.",
            found_count=0,
            finished=True,
            error_code="no_public_posts_found",
            commit=True,
        )
        return []

    if not (page.name or "").strip().lower().startswith("r/") or len((page.name or "").strip()) < 3:
        page.name = f"r/{sub}"[:255]
    db.flush()

    cap = _target_comment_count()
    new_posts: list[MonitoredPost] = []
    import json as _json

    _set_page_scan_state(
        db,
        page,
        "processing",
        f"Đã nhận {len(posts)} bài. Đang tải tối đa {cap} bình luận/bài (ranking Reddit: new/hot ảnh hưởng thứ tự; mod có thể xóa/ẩn BL)...",
        found_count=len(posts),
        commit=True,
    )

    for p in posts:
        if scan_deadline is not None and time.monotonic() > scan_deadline:
            _set_page_scan_state(
                db,
                page,
                "partial",
                f"Hết thời gian quét. Đã xử lý {len(new_posts)} bài Reddit; bấm quét lại để tiếp tục.",
                found_count=len(new_posts),
                finished=True,
                commit=True,
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
            return new_posts

        post_id = (p.get("id") or "").strip()
        if not post_id:
            continue
        permalink = (p.get("permalink") or "").strip()
        post_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else f"https://www.reddit.com/r/{sub}/comments/{post_id}"
        title = (p.get("title") or "").strip()
        selftext = (p.get("selftext") or "").strip()
        body = f"{title}\n\n{selftext}".strip() or title
        sentiment_data = (
            analyze_sentiment(body[:512], model_key=_SENTIMENT_MODEL_KEY) if body else {"label": "neutral", "score": 0.5}
        )
        emotion_data = ml_service.detect_emotion(body[:512]) if body else {}

        existing = (
            db.query(MonitoredPost)
            .filter(MonitoredPost.page_id == page.id, MonitoredPost.fb_post_id == post_id)
            .first()
        )

        ext_url = (p.get("url") or "").strip()
        img_json = None
        media_json = None
        if ext_url.startswith("http") and "reddit.com" not in ext_url.lower():
            img_json = _json.dumps([ext_url], ensure_ascii=False)
            media_json = _json.dumps([{"type": "link", "url": ext_url, "order": 0}], ensure_ascii=False)

        if existing:
            post = existing
            post.post_url = post_url[:500]
            post.platform = "reddit"
            post.author_name = (title or post.author_name or "")[:255]
            post.content_text = (body or "")[:8000]
            post.image_urls = img_json or post.image_urls
            post.media_items_json = media_json or post.media_items_json
            post.like_count = int(p.get("num_comments") or 0)
            post.sentiment = sentiment_data.get("label", post.sentiment or "neutral")
            post.sentiment_score = sentiment_data.get("score", post.sentiment_score or 0.5)
            post.emotion_label = emotion_data.get("label") or post.emotion_label
        else:
            posted_at = None
            ts = p.get("created_utc")
            if ts is not None:
                try:
                    posted_at = datetime.fromtimestamp(float(ts), tz=timezone.utc)
                except Exception:
                    posted_at = None
            post = MonitoredPost(
                page_id=page.id,
                platform="reddit",
                post_url=post_url[:500],
                fb_post_id=post_id,
                content_text=(body or "")[:8000],
                image_urls=img_json,
                media_items_json=media_json,
                author_name=(title or f"r/{sub}")[:255],
                posted_at=posted_at,
                view_count=None,
                like_count=int(p.get("num_comments") or 0),
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
                emotion_label=emotion_data.get("label"),
            )
            db.add(post)
        db.flush()

        db.query(PageComment).filter(PageComment.post_id == post.id).delete(synchronize_session=False)
        raw_rows = fetch_post_comments_flat(sub, post_id, limit=min(cap, 50))
        pos = neg = neu = 0
        content_for_cmp = (post.content_text or "").strip()
        for rc in raw_rows:
            c_text = (rc.get("comment_text") or "").strip()
            if len(c_text) < 2:
                continue
            if content_for_cmp and comment_resembles_post_body(c_text, content_for_cmp):
                continue
            uname = (rc.get("username") or "").strip()
            c_hash = _comment_identity_hash(c_text, uname)
            c_sent = analyze_sentiment(c_text[:512], model_key=_SENTIMENT_MODEL_KEY)
            c_em = ml_service.detect_emotion(c_text[:512]) if c_text else {}
            label = c_sent.get("label", "neutral")
            if label == "positive":
                pos += 1
            elif label == "negative":
                neg += 1
            else:
                neu += 1
            db.add(
                PageComment(
                    post_id=post.id,
                    comment_text=c_text[:2000],
                    username=uname[:255] or "reddit",
                    like_count=max(0, int(rc.get("like_score") or 0)),
                    reply_count=0,
                    sentiment=label,
                    sentiment_score=c_sent.get("score", 0.5),
                    emotion_label=c_em.get("label"),
                    comment_hash=c_hash,
                    created_at=rc.get("created_at"),
                )
            )

        post.total_comments = pos + neg + neu
        post.positive_count = pos
        post.negative_count = neg
        post.neutral_count = neu
        post.ai_summary = _build_comment_trend_summary(pos, neg, neu)
        post.last_comment_scan_at = datetime.utcnow()
        total = max(1, post.total_comments)
        neg_ratio = neg / total
        risk = score_content_risk(
            sentiment=post.sentiment,
            negative_ratio=neg_ratio,
            comment_count=post.total_comments,
            reaction_count=0,
            share_count=0,
            text=body or title or "",
        )
        post.risk_score = risk["score"]
        post.risk_level = risk["level"]
        if risk.get("reasons"):
            post.ai_summary = f"{post.ai_summary} Lý do rủi ro: {'; '.join(risk['reasons'][:2])}."

        if not existing:
            new_posts.append(post)

        db.flush()

    page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if page:
        page.last_scanned_at = datetime.utcnow()
        cleanup_old_data(db, page, max_posts=_max_saved_posts_per_source(), commit=False)
        page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
        page.scan_status = "success"
        page.scan_message = (
            f"Reddit API: đã đồng bộ {len(posts)} bài từ r/{sub}; tối đa {cap} BL/bài (OAuth read)."
        )
        page.scan_found_count = len(posts)
        page.scan_finished_at = datetime.utcnow()
        page.health_status = "healthy"
        page.last_error_code = None
        try:
            db.commit()
        except Exception:
            db.rollback()

    return new_posts


def _scan_youtube_channel(
    db: Session,
    page: MonitoredPage,
    scan_deadline: float | None,
    *,
    quick_mode: bool,
) -> list[MonitoredPost]:
    """Lấy video upload + mô tả + BL qua YouTube Data API v3 (không HTML crawl)."""
    page_id = int(page.id)
    page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if not page:
        return []

    _set_page_scan_state(
        db,
        page,
        "scanning",
        "Đang kết nối YouTube Data API và lấy danh sách video đăng tải...",
        found_count=0,
        started=True,
        commit=True,
    )

    if not is_youtube_configured():
        _set_page_scan_state(
            db,
            page,
            "failed",
            "Chưa cấu hình YOUTUBE_API_KEY. Thêm key vào backend/.env và bật YouTube Data API v3 trên Google Cloud.",
            finished=True,
            error_code="youtube_api_key_missing",
            health_status="invalid_url",
            commit=True,
        )
        return []

    vid_focus = extract_video_id(page.url or "") or extract_video_id(page.normalized_url or "")
    video_ids: list[str] = []

    if vid_focus:
        details0 = get_video_details(vid_focus)
        if details0:
            title0 = (details0.get("title") or "").strip()
            chan0 = (details0.get("channel") or "").strip()
            if _looks_invalid_page_name(page.name or "") or len((page.name or "").strip()) < 3:
                page.name = (f"{title0}" if not chan0 else f"{title0} — {chan0}")[:255]
            thumb0 = (details0.get("thumbnail") or "").strip()
            if thumb0:
                page.avatar_url = thumb0[:500]
        db.flush()
        video_ids = [vid_focus]
        _set_page_scan_state(
            db,
            page,
            "discovering",
            "Đang đồng bộ 1 video theo URL (mô tả + bình luận)...",
            commit=True,
        )
    else:
        if not is_youtube_channel_url(page.url):
            _set_page_scan_state(
                db,
                page,
                "failed",
                "URL không phải link kênh YouTube. Hãy dùng dạng youtube.com/@ten, /channel/UC…, /c/… hoặc /user/… — hoặc URL một video (/watch, shorts, youtu.be).",
                finished=True,
                error_code="invalid_url",
                health_status="invalid_url",
                commit=True,
            )
            return []

        ch = resolve_youtube_channel(page.url)
        if not ch or not ch.get("channel_id"):
            _set_page_scan_state(
                db,
                page,
                "failed",
                "Không nhận diện được kênh YouTube từ URL (API không trả dữ liệu hoặc URL không khớp handle/channel).",
                finished=True,
                error_code="youtube_channel_resolve_failed",
                health_status="invalid_url",
                commit=True,
            )
            return []

        uploads = (ch.get("uploads_playlist_id") or "").strip()
        if not uploads:
            _set_page_scan_state(
                db,
                page,
                "failed",
                "Kênh không có playlist uploads (có thể kênh ẩn hoặc API không đủ quyền).",
                finished=True,
                error_code="youtube_no_uploads_playlist",
                health_status="invalid_url",
                commit=True,
            )
            return []

        if (ch.get("title") or "").strip() and (
            _looks_invalid_page_name(page.name or "") or len((page.name or "").strip()) < 3
        ):
            page.name = (ch.get("title") or page.name)[:255]
        if (ch.get("thumbnail") or "").strip():
            page.avatar_url = (ch.get("thumbnail") or page.avatar_url)[:500]
        if (ch.get("description") or "").strip():
            page.description = (ch.get("description") or page.description)[:4000]
        db.flush()

        max_videos = min(int(page.max_posts_per_scan or 15), 8 if quick_mode else 20)
        if scan_deadline is not None:
            max_videos = min(max_videos, 12)

        _set_page_scan_state(
            db,
            page,
            "discovering",
            f"Đang lấy tối đa {max_videos} video gần nhất từ playlist đăng tải...",
            commit=True,
        )

        video_ids = list_uploaded_video_ids(uploads, max_results=max_videos)
        if not video_ids:
            _set_page_scan_state(
                db,
                page,
                "partial",
                "Playlist uploads không có video public hoặc rỗng.",
                found_count=0,
                finished=True,
                error_code="no_public_posts_found",
                commit=True,
            )
            return []

    full_scan = bool(getattr(settings, "YOUTUBE_FULL_SCAN_ENABLED", True))
    cap = (
        int(getattr(settings, "YOUTUBE_MAX_COMMENTS_PER_VIDEO", 5000) or 5000)
        if full_scan
        else _youtube_monitor_comment_target()
    )
    yt_order = _youtube_comment_order()
    new_posts: list[MonitoredPost] = []
    import json as _json

    _set_page_scan_state(
        db,
        page,
        "processing",
        f"Đã tìm {len(video_ids)} video. Đang tải mô tả + quét tối đa {cap} bình luận/video (YouTube API)...",
        found_count=len(video_ids),
        commit=True,
    )

    for vid in video_ids:
        if scan_deadline is not None and time.monotonic() > scan_deadline:
            _set_page_scan_state(
                db,
                page,
                "partial",
                f"Hết thời gian quét. Đã xử lý {len(new_posts)} video; bấm quét lại để tiếp tục.",
                found_count=len(new_posts),
                finished=True,
                commit=True,
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
            return new_posts

        details = get_video_details(vid, description_max=8000)
        if not details:
            continue

        raw_rows = get_video_comments(
            vid,
            max_results=cap,
            order=yt_order,
            sentiment_model_key=_SENTIMENT_MODEL_KEY,
        )

        existing = (
            db.query(MonitoredPost)
            .filter(
                MonitoredPost.page_id == page.id,
                MonitoredPost.fb_post_id == vid,
            )
            .first()
        )

        desc = (details.get("description") or "").strip()
        title = (details.get("title") or "").strip()
        body = desc if desc else title
        sentiment_data = analyze_sentiment((body or title)[:512], model_key=_SENTIMENT_MODEL_KEY) if (body or title) else {"label": "neutral", "score": 0.5}
        emotion_data = ml_service.detect_emotion((body or title)[:512]) if (body or title) else {}

        thumb = (details.get("thumbnail") or "").strip()
        img_json = _json.dumps([thumb], ensure_ascii=False) if thumb else None
        mi = [{"type": "thumbnail", "url": thumb, "order": 0}] if thumb else []
        media_json = _json.dumps(mi[:8], ensure_ascii=False) if mi else None

        if existing:
            post = existing
            post.post_url = details["url"]
            post.platform = "youtube"
            post.author_name = (title or post.author_name or "")[:255]
            post.content_text = (body or "")[:8000]
            post.image_urls = img_json or post.image_urls
            post.media_items_json = media_json or post.media_items_json
            post.view_count = details.get("view_count")
            post.like_count = details.get("like_count")
            post.posted_at = None
            if details.get("published_at"):
                try:
                    post.posted_at = datetime.fromisoformat(str(details["published_at"]).replace("Z", "+00:00"))
                except Exception:
                    pass
            post.sentiment = sentiment_data.get("label", post.sentiment or "neutral")
            post.sentiment_score = sentiment_data.get("score", post.sentiment_score or 0.5)
            post.emotion_label = emotion_data.get("label") or post.emotion_label
        else:
            posted_at = None
            if details.get("published_at"):
                try:
                    posted_at = datetime.fromisoformat(str(details["published_at"]).replace("Z", "+00:00"))
                except Exception:
                    posted_at = None
            post = MonitoredPost(
                page_id=page.id,
                platform="youtube",
                post_url=details["url"],
                fb_post_id=vid,
                content_text=(body or "")[:8000],
                image_urls=img_json,
                media_items_json=media_json,
                author_name=(title or "YouTube")[:255],
                posted_at=posted_at,
                view_count=details.get("view_count"),
                like_count=details.get("like_count"),
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
                emotion_label=emotion_data.get("label"),
            )
            db.add(post)
        db.flush()

        _replace_post_comments_from_youtube_rows(
            db,
            post,
            raw_rows,
            body=body or "",
            title=title or "",
            details=details,
        )

        if not existing:
            new_posts.append(post)

        db.flush()
        # Tránh hai thực thể cùng PK trong identity map khi lặp nhiều video.
        try:
            db.expunge(post)
        except Exception:
            pass

    page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if page:
        page.last_scanned_at = datetime.utcnow()
        cleanup_old_data(db, page, max_posts=_max_saved_posts_per_source(), commit=False)
        page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
        page.scan_status = "success"
        page.scan_message = (
            f"YouTube API: đã đồng bộ 1 video theo URL; mô tả + tối đa {cap} BL."
            if vid_focus
            else f"YouTube API: đã đồng bộ {len(video_ids)} video gần nhất; mô tả + tối đa {cap} BL/video."
        )
        page.scan_found_count = len(video_ids)
        page.scan_finished_at = datetime.utcnow()
        page.health_status = "healthy"
        page.last_error_code = None
        try:
            db.commit()
        except Exception:
            db.rollback()

    return new_posts


def scan_page_for_new_posts(
    db: Session,
    page: MonitoredPage,
    scan_deadline: float | None = None,
    target_posts: int | None = None,
    quick_mode: bool = False,
    first_run: bool = False,
) -> list[MonitoredPost]:
    """Discover new posts from a monitored page and save them to DB."""
    page_id = int(page.id)
    page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if not page:
        logger.info("scan_page_for_new_posts: page_id=%s không còn tồn tại, bỏ qua.", page_id)
        return []
    if getattr(page, "is_demo_data", False):
        cnt = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id).count()
        pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if pg:
            _set_page_scan_state(
                db,
                pg,
                "success",
                "Dữ liệu minh họa (demo) đã có sẵn — không crawl Facebook/Instagram/TikTok thật.",
                found_count=cnt,
                finished=True,
                commit=True,
            )
        return []
    platform = _detect_monitor_platform(page.url)
    if platform == "facebook" and not _page_monitor_facebook_enabled():
        cnt = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id).count()
        pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if pg:
            _set_page_scan_state(
                db,
                pg,
                "success",
                "Facebook Page Monitor đang tắt để giảm tải hệ thống (không crawl thật).",
                found_count=cnt,
                finished=True,
                commit=True,
            )
        return []
    if _page_monitor_social_demo_only() and platform in {"facebook", "instagram", "tiktok"}:
        return _social_demo_only_monitor_scan(db, page, page_id)
    if first_run:
        logger.info("[first_run] scan_page_for_new_posts page_id=%s quick_mode=%s", page_id, quick_mode)
    _set_page_scan_state(
        db,
        page,
        "scanning",
        "Đang phân tích nguồn và chuẩn bị lấy bài viết gần nhất...",
        found_count=0,
        started=True,
        commit=True,
    )
    if platform == "youtube" or page.page_type == "youtube":
        try:
            return _scan_youtube_channel(db, page, scan_deadline, quick_mode=quick_mode)
        except Exception as yt_exc:
            logger.exception("scan_page_for_new_posts youtube path fatal page_id=%s", page_id)
            try:
                db.rollback()
            except Exception:
                pass
            pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if pg:
                _set_page_scan_state(
                    db,
                    pg,
                    "failed",
                    f"Lỗi không mong đợi khi quét YouTube: {yt_exc}"[:900],
                    finished=True,
                    commit=True,
                )
            return []
    if platform == "reddit" or page.page_type == "reddit":
        try:
            return _scan_reddit_subreddit(db, page, scan_deadline, quick_mode=quick_mode)
        except Exception as rd_exc:
            logger.exception("scan_page_for_new_posts reddit path fatal page_id=%s", page_id)
            try:
                db.rollback()
            except Exception:
                pass
            pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if pg:
                _set_page_scan_state(
                    db,
                    pg,
                    "failed",
                    f"Lỗi không mong đợi khi quét Reddit: {rd_exc}"[:900],
                    finished=True,
                    commit=True,
                )
            return []
    if platform in {"instagram", "tiktok"} or page.page_type in {"instagram", "tiktok"}:
        plat = platform if platform in {"instagram", "tiktok"} else page.page_type
        try:
            return _scan_public_social_profile(
                db,
                page,
                plat,
                scan_deadline,
                quick_mode=quick_mode,
            )
        except Exception as soc_exc:
            logger.exception("scan_page_for_new_posts social path fatal page_id=%s", page_id)
            try:
                db.rollback()
            except Exception:
                pass
            pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
            if pg:
                _set_page_scan_state(
                    db,
                    pg,
                    "failed",
                    f"Lỗi không mong đợi khi quét {plat}: {soc_exc}"[:900],
                    finished=True,
                    commit=True,
                )
            return []
    if int(page.max_posts_per_scan or 0) < _target_post_count():
        page.max_posts_per_scan = _target_post_count()
        db.flush()
    slug = _extract_page_slug(page.url)
    if not slug:
        _set_page_scan_state(
            db,
            page,
            "failed",
            "Không nhận diện được URL Facebook. Hãy dùng link fanpage, profile public hoặc group public.",
            finished=True,
            commit=True,
        )
        return []
    # Tự sửa tên/ảnh nếu dữ liệu cũ bị fallback "Profile Php?Id=..."
    if _looks_invalid_page_name(page.name or "") or not (page.avatar_url or "").strip():
        try:
            changed = False
            if _looks_invalid_page_name(page.name or ""):
                # Try lightweight page-name crawl first (mbasic/m.facebook), then Crawl4AI fallback.
                repaired_name = (_crawl_page_name(slug) or "").strip()
                if repaired_name and not _looks_invalid_page_name(repaired_name):
                    page.name = repaired_name
                    changed = True
            if _looks_invalid_page_name(page.name or "") or not (page.avatar_url or "").strip():
                meta = _crawl_page_meta_via_crawl4ai(slug)
                if _looks_invalid_page_name(page.name or "") and meta.get("name"):
                    page.name = meta["name"]
                    changed = True
                if not (page.avatar_url or "").strip() and meta.get("avatar_url"):
                    page.avatar_url = meta["avatar_url"]
                    changed = True
            if changed:
                db.commit()
                db.refresh(page)
        except Exception as e:
            try:
                db.rollback()
            except Exception:
                pass
            logger.info("Skip profile meta refresh page_id=%s: %s", page.id, e)

    try:
        removed = dedupe_monitored_posts_for_page(db, page.id)
        if removed:
            logger.info("Dedupe: đã xóa %s bài trùng (page_id=%s)", removed, page.id)
        removed_by_content = dedupe_monitored_posts_by_content_for_page(db, page.id)
        if removed_by_content:
            logger.info("Dedupe-content: đã xóa %s bài trùng nội dung (page_id=%s)", removed_by_content, page.id)
        page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
        db.commit()
        # Tránh StaleDataError: identity map còn tham chiếu hàng đã xóa / cập nhật lệch
        db.expire_all()
        _pid = page.id
        page = db.query(MonitoredPage).filter(MonitoredPage.id == _pid).first()
        if not page:
            logger.warning("scan_page_for_new_posts: page id=%s không còn sau dedupe", _pid)
            return []
    except Exception as e:
        logger.warning("Dedupe rollback: %s", e)
        db.rollback()
        _pid = page.id
        page = db.query(MonitoredPage).filter(MonitoredPage.id == _pid).first()
        if not page:
            return []

    requested_posts = int(target_posts or page.max_posts_per_scan or _target_post_count())
    requested_posts = max(1, min(120, requested_posts))
    _set_page_scan_state(
        db,
        page,
        "discovering",
        "Đang lấy danh sách bài viết gần nhất từ nguồn công khai...",
        commit=True,
    )
    try:
        remaining_c4ai = None
        if scan_deadline is not None:
            remaining_c4ai = max(25, int(scan_deadline - time.monotonic()) - 4)
        raw_posts, discover_meta = discover_posts_from_page(
            slug,
            max_posts=requested_posts if quick_mode else max(_target_post_count(), requested_posts),
            crawl4ai_timeout=remaining_c4ai,
        )
    except Exception as disc_exc:
        logger.exception("discover_posts_from_page failed page_id=%s slug=%s", page_id, slug)
        pg = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
        if pg:
            _set_page_scan_state(
                db,
                pg,
                "failed",
                f"Không lấy được danh sách bài từ Facebook: {disc_exc}"[:850],
                found_count=0,
                finished=True,
                error_code="discover_failed",
                commit=True,
            )
        return []
    direct_post_url = _normalize_discovered_post_url(page.url) if _is_direct_fb_post_url(page.url) else ""
    if direct_post_url:
        direct_id = _extract_fb_post_id(direct_post_url)
        if direct_id and all((p.get("fb_post_id") or _extract_fb_post_id(p.get("post_url") or "")) != direct_id for p in raw_posts):
            raw_posts.insert(0, {
                "post_url": direct_post_url,
                "fb_post_id": direct_id,
                "snippet": "",
                "author_name": page.name or "",
            })
            raw_posts = raw_posts[:requested_posts]
            _log_reason("direct_post_seeded", page_id=page.id, post_url=direct_post_url[:160])
    if raw_posts:
        _set_page_scan_state(
            db,
            page,
            "processing",
            f"Đã tìm thấy {len(raw_posts)} bài viết. Đang lưu dữ liệu thật vào hệ thống...",
            found_count=len(raw_posts),
            commit=True,
        )
    else:
        disc_err = (discover_meta or {}).get("error_code") or "no_public_posts_found"
        needs_ck = bool((discover_meta or {}).get("needs_cookie"))
        msg_fb_login = (
            "Facebook hiển thị trang đăng nhập (login wall). "
            "Thêm FACEBOOK_COOKIE hoặc FACEBOOK_STORAGE_STATE trong backend/.env để crawler có phiên hợp lệ. "
            + _facebook_access_hint()
        )
        if disc_err == "login_wall" or needs_ck:
            scan_msg = msg_fb_login
            health = "needs_cookie"
            err_code = "login_wall"
        else:
            scan_msg = (
                "Không tìm thấy bài viết công khai. Có thể link không hợp lệ, nguồn private/không công khai, Facebook đang chặn crawler, hoặc parser chưa nhận dạng được nội dung. "
                + _facebook_access_hint()
            )
            health = (
                "needs_cookie"
                if ("cookie" in _facebook_access_hint().lower() or "storage" in _facebook_access_hint().lower())
                else "blocked"
            )
            err_code = disc_err
        _set_page_scan_state(
            db,
            page,
            "failed",
            scan_msg,
            found_count=0,
            finished=True,
            error_code=err_code,
            health_status=health,
            commit=True,
        )
        return []
    new_posts: list[MonitoredPost] = []

    for raw in raw_posts:
        # Trang có thể bị user xóa ngay trong lúc scheduler đang quét.
        if not db.query(MonitoredPage.id).filter(MonitoredPage.id == page_id).first():
            logger.info("scan_page_for_new_posts: page_id=%s đã bị xóa khi đang quét, dừng sớm.", page_id)
            return new_posts
        if scan_deadline is not None and time.monotonic() > scan_deadline:
            logger.warning(
                "Hết ngân sách thời gian quét, dừng sớm — page_id=%s (tránh chạy quá lâu)",
                page.id,
            )
            _set_page_scan_state(
                db,
                page,
                "partial" if new_posts else "failed",
                (
                    f"Đã hết thời gian quét. Đã lưu {len(new_posts)} bài; có thể quét lại để lấy thêm."
                    if new_posts
                    else "Đã hết thời gian quét trước khi lưu được bài nào. Facebook có thể đang phản hồi chậm hoặc chặn truy cập."
                ),
                found_count=len(new_posts),
                finished=True,
                commit=True,
            )
            break

        post_url = _sanitize_fb_post_url_for_crawl((raw.get("post_url") or "").strip())
        fb_id = _safe_fb_post_id_value(_canonical_fb_story_key(post_url))
        if not fb_id:
            continue

        existing = db.query(MonitoredPost).filter(
            MonitoredPost.page_id == page.id,
            or_(
                MonitoredPost.fb_post_id == fb_id,
                MonitoredPost.post_url == post_url,
            ),
        ).first()
        if existing:
            # Nếu đã có bản ghi nhưng thiếu nội dung/bình luận, thử bù dữ liệu thay vì bỏ qua.
            if _is_missing_post_content(existing.content_text) or int(existing.total_comments or 0) == 0:
                try:
                    backfill_comments_for_monitored_post(db, existing)
                    db.flush()
                except Exception as e:
                    _log_reason(
                        "backfill_existing_failed",
                        page_id=page.id,
                        post_id=existing.id,
                        error=str(e)[:180],
                    )
            continue

        # SAVEPOINT: một bài lỗi không rollback cả lô (trước đây 0 bài hiển thị nếu 1 bài fail)
        try:
            with db.begin_nested():
                # Rate limiting between requests. Initial scan is optimized to show first posts quickly.
                time.sleep(max(0.5, min(2, settings.PAGE_MONITOR_RATE_LIMIT_SECONDS)) if quick_mode else max(2, settings.PAGE_MONITOR_RATE_LIMIT_SECONDS))

                post_data: dict[str, Any] | None = None
                last_scan_error = ""
                max_attempts = 1 if quick_mode else _scan_post_retry_attempts()
                if quick_mode:
                    # Initial scan prioritizes visible progress: save real discovered post URLs first,
                    # then scheduled repair/background scans can enrich content/comments.
                    post_data = {
                        "content_text": (raw.get("snippet") or "").strip(),
                        "author_name": raw.get("author_name") or page.name,
                        "comments": [],
                        "image_urls": [],
                    }
                else:
                    for attempt in range(1, max_attempts + 1):
                        try:
                            post_data = crawl_post_content(raw["post_url"])
                            break
                        except Exception as scan_err:
                            last_scan_error = str(scan_err)
                            _log_reason(
                                "post_crawl_retry",
                                attempt=attempt,
                                page_id=page.id,
                                post_url=(post_url or "")[:120],
                                error=last_scan_error[:180],
                            )
                            if attempt < max_attempts:
                                time.sleep(_scan_post_retry_backoff_seconds(attempt))
                                continue
                if post_data is None:
                    raise RuntimeError(last_scan_error or "crawl_post_content_failed")
                content = post_data.get("content_text", "")
                if not (content or "").strip():
                    raw_snippet = (raw.get("snippet") or "").strip()
                    content = raw_snippet or f"Nội dung bài viết chưa trích xuất được. Nguồn: {post_url}"
                image_urls = post_data.get("image_urls", [])
                raw_comments = post_data.get("comments", [])
                has_comment_signal = any(len((c.get("text") or "").strip()) >= 3 for c in raw_comments)
                # Bỏ bài vô nghĩa (không text, không ảnh, không comment) để tránh rác hiển thị.
                if _is_missing_post_content(content) and not image_urls and not has_comment_signal:
                    if quick_mode:
                        content = ""
                    else:
                        _log_reason(
                            "skip_low_signal_post",
                            page_id=page.id,
                            post_url=(post_url or "")[:140],
                        )
                        continue
                normalized_content = _normalize_post_text_for_dedupe(content)

                # Chặn bài trùng nội dung trong cùng page (khác URL nhưng text gần như giống nhau)
                if normalized_content:
                    sibling_posts = (
                        db.query(MonitoredPost.id, MonitoredPost.content_text)
                        .filter(MonitoredPost.page_id == page.id)
                        .order_by(MonitoredPost.id.desc())
                        .limit(80)
                        .all()
                    )
                    duplicate_content = False
                    for sp_id, sp_text in sibling_posts:
                        n_sp = _normalize_post_text_for_dedupe(sp_text)
                        if not n_sp:
                            continue
                        if n_sp == normalized_content:
                            duplicate_content = True
                            break
                        if len(n_sp) >= 120 and len(normalized_content) >= 120:
                            if n_sp in normalized_content or normalized_content in n_sp:
                                duplicate_content = True
                                break
                    if duplicate_content:
                        _log_reason(
                            "skip_duplicated_content",
                            page_id=page.id,
                            post_url=(post_url or "")[:140],
                        )
                        continue

                sentiment_data = {"label": "neutral", "score": 0.5}
                if content and len(content) > 10:
                    sentiment_data = analyze_sentiment(content[:512], model_key=_SENTIMENT_MODEL_KEY)
                emotion_data = ml_service.detect_emotion(content[:512]) if content else {}

                import json as _json

                _fb_media_tmp = {"platform": "facebook", "post_url": post_url, "image_urls": list(image_urls or [])}
                finalize_social_post_dict(_fb_media_tmp)
                mi_fb = _fb_media_tmp.get("media_items") or []
                image_urls_json = _json.dumps(_fb_media_tmp.get("image_urls") or image_urls or []) if (_fb_media_tmp.get("image_urls") or image_urls) else None
                media_items_json_fb = _json.dumps(mi_fb[:16], ensure_ascii=False) if mi_fb else None

                post = MonitoredPost(
                    page_id=page.id,
                    platform="facebook",
                    post_url=post_url,
                    fb_post_id=fb_id,
                    content_text=content[:5000] if content else None,
                    image_urls=image_urls_json,
                    media_items_json=media_items_json_fb,
                    author_name=(post_data.get("author_name") or page.name),
                    sentiment=sentiment_data.get("label", "neutral"),
                    sentiment_score=sentiment_data.get("score", 0.5),
                    emotion_label=emotion_data.get("label"),
                )
                db.add(post)
                db.flush()

                pos = neg = neu = 0
                content_for_cmp = (content or "").strip()
                existing_comment_keys: set[str] = set()
                for rc in raw_comments:
                    c_text = rc.get("text", "").strip()
                    if len(c_text) < 3 or is_invalid_fb_comment_text(c_text):
                        continue
                    if content_for_cmp and comment_resembles_post_body(c_text, content_for_cmp):
                        continue
                    uname = (rc.get("username") or "").strip()

                    c_hash = _comment_identity_hash(c_text, uname)
                    if c_hash in existing_comment_keys:
                        continue
                    existing_comment_keys.add(c_hash)
                    c_sentiment = analyze_sentiment(c_text[:512], model_key=_SENTIMENT_MODEL_KEY)
                    c_emotion = ml_service.detect_emotion(c_text[:512]) if c_text else {}
                    label = c_sentiment.get("label", "neutral")
                    if label == "positive":
                        pos += 1
                    elif label == "negative":
                        neg += 1
                    else:
                        neu += 1

                    comment = PageComment(
                        post_id=post.id,
                        comment_text=c_text[:2000],
                        username=uname,
                        like_count=max(0, int(rc.get("like_count") or 0)),
                        reply_count=max(0, int(rc.get("reply_count") or 0)),
                        sentiment=label,
                        sentiment_score=c_sentiment.get("score", 0.5),
                        emotion_label=c_emotion.get("label"),
                        comment_hash=c_hash,
                    )
                    db.add(comment)

                post.total_comments = pos + neg + neu
                post.positive_count = pos
                post.negative_count = neg
                post.neutral_count = neu
                post.ai_summary = _build_comment_trend_summary(pos, neg, neu)
                post.last_comment_scan_at = datetime.utcnow()

                total = max(1, post.total_comments)
                neg_ratio = neg / total
                risk = score_content_risk(
                    sentiment=post.sentiment,
                    negative_ratio=neg_ratio,
                    comment_count=post.total_comments,
                    text=content or "",
                )
                post.risk_score = risk["score"]
                post.risk_level = risk["level"]
                if risk.get("reasons"):
                    post.ai_summary = f"{post.ai_summary} Lý do rủi ro: {'; '.join(risk['reasons'][:2])}."

                new_posts.append(post)
            page.total_posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page.id).count()
            page.last_scanned_at = datetime.utcnow()
            _set_page_scan_state(
                db,
                page,
                "processing",
                f"Đã lưu {len(new_posts)} bài viết. Tiếp tục lấy bài còn lại...",
                found_count=len(new_posts),
            )
            db.commit()
            db.refresh(page)
            if quick_mode and len(new_posts) >= requested_posts:
                break
        except Exception as e:
            logger.warning(
                "Bỏ qua một bài khi quét page_id=%s url=%s: %s",
                page.id,
                (post_url or "")[:120],
                e,
            )
            # Nếu lỗi khóa ngoại xảy ra do page/post vừa bị xóa, dừng vòng để tránh làm hỏng session.
            if isinstance(e, IntegrityError) or "FOREIGN KEY constraint failed" in str(e):
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.info("scan_page_for_new_posts: rollback do foreign key conflict page_id=%s", page_id)
                return new_posts
            continue

    current_page = db.query(MonitoredPage).filter(MonitoredPage.id == page_id).first()
    if not current_page:
        logger.info("scan_page_for_new_posts: page_id=%s đã bị xóa trước khi commit.", page_id)
        try:
            db.rollback()
        except Exception:
            pass
        return new_posts

    try:
        cleanup_old_data(db, current_page, max_posts=_max_saved_posts_per_source(), commit=False)
        if new_posts:
            # Flushed inserts are visible to this session's count; do not add len(new_posts) again
            current_page.total_posts = db.query(MonitoredPost).filter(
                MonitoredPost.page_id == current_page.id
            ).count()
            current_page.last_scanned_at = datetime.utcnow()
            current_page.scan_status = "success" if len(new_posts) >= min(5, len(raw_posts)) else "partial"
            current_page.scan_message = (
                f"Đã crawl và lưu {len(new_posts)} bài viết thật."
                if current_page.scan_status == "success"
                else f"Đã lưu {len(new_posts)} bài. Một số bài thiếu nội dung hoặc bị chặn khi truy cập."
            )
            current_page.scan_found_count = len(new_posts)
            current_page.scan_finished_at = datetime.utcnow()
            db.commit()
            logger.info(f"Page '{current_page.name}': found {len(new_posts)} new posts")
        else:
            current_page.last_scanned_at = datetime.utcnow()
            existing_total = db.query(MonitoredPost).filter(MonitoredPost.page_id == current_page.id).count()
            current_page.total_posts = existing_total
            current_page.scan_status = "success" if existing_total > 0 else "failed"
            current_page.scan_message = (
                "Quét xong: chưa có bài mới, dữ liệu cũ vẫn đang được hiển thị."
                if existing_total > 0
                else (
                    "Đã tìm thấy link bài viết nhưng chưa lưu được bài nào. "
                    "Nguồn có thể không công khai đầy đủ hoặc Facebook đang chặn crawler."
                    if raw_posts
                    else "Không tìm thấy bài viết công khai từ nguồn này."
                )
            )
            current_page.scan_found_count = 0
            current_page.scan_finished_at = datetime.utcnow()
            db.commit()
    except (StaleDataError, IntegrityError) as e:
        logger.warning("scan_page_for_new_posts commit conflict page_id=%s: %s", page_id, e)
        try:
            db.rollback()
        except Exception:
            pass

    return new_posts


def cleanup_old_data(db: Session, page: MonitoredPage, max_posts: int | None = None, commit: bool = True) -> int:
    """Delete posts older than retention_days and keep latest N per source. Returns count deleted."""
    cutoff = datetime.utcnow() - timedelta(days=page.retention_days)
    old_posts = db.query(MonitoredPost).filter(
        MonitoredPost.page_id == page.id,
        MonitoredPost.created_at < cutoff,
        MonitoredPost.is_alerted == False,
    ).all()

    to_delete: list[MonitoredPost] = list(old_posts)
    keep = _max_saved_posts_per_source() if max_posts is None else max(10, min(50, int(max_posts or 50)))
    latest_ids = {
        row.id for row in db.query(MonitoredPost.id)
        .filter(MonitoredPost.page_id == page.id)
        .order_by(MonitoredPost.created_at.desc(), MonitoredPost.id.desc())
        .limit(keep)
        .all()
    }
    overflow_posts = []
    if latest_ids:
        overflow_posts = db.query(MonitoredPost).filter(
            MonitoredPost.page_id == page.id,
            ~MonitoredPost.id.in_(latest_ids),
            MonitoredPost.is_alerted == False,
        ).all()
    seen_delete_ids = {p.id for p in to_delete}
    for post in overflow_posts:
        if post.id not in seen_delete_ids:
            to_delete.append(post)
            seen_delete_ids.add(post.id)

    count = len(to_delete)
    for post in to_delete:
        db.delete(post)

    if count > 0:
        db.flush()
        page.total_posts = db.query(MonitoredPost).filter(
            MonitoredPost.page_id == page.id,
        ).count()
        if commit:
            db.commit()
        logger.info(f"Cleaned up {count} old posts from '{page.name}'")

    return count


def _page_comment_window_stats(db: Session, page_id: int, hours: int = 24) -> dict[str, Any]:
    """Thống kê sentiment trên bình luận trong cửa sổ giờ (mặc định 24h)."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    comments = (
        db.query(PageComment)
        .join(MonitoredPost, PageComment.post_id == MonitoredPost.id)
        .filter(MonitoredPost.page_id == page_id)
        .filter(PageComment.created_at.isnot(None))
        .filter(PageComment.created_at >= cutoff)
        .all()
    )
    total = len(comments)
    neg = sum(1 for c in comments if (c.sentiment or "").lower() == "negative")
    pos = sum(1 for c in comments if (c.sentiment or "").lower() == "positive")
    neu = total - neg - pos
    neg_ratio = (neg / total) if total else None
    return {
        "comments_count_24h": total,
        "negative_comments_24h": neg,
        "positive_comments_24h": pos,
        "neutral_comments_24h": neu,
        "negative_ratio_24h": round(neg_ratio, 4) if neg_ratio is not None else None,
    }


def get_page_aggregate_stats(db: Session, page_id: int) -> dict[str, Any]:
    """Compute aggregate sentiment stats for a monitored page."""
    posts = db.query(MonitoredPost).filter(MonitoredPost.page_id == page_id).all()

    total = len(posts)
    pos_posts = sum(1 for p in posts if p.sentiment == "positive")
    neg_posts = sum(1 for p in posts if p.sentiment == "negative")
    neu_posts = total - pos_posts - neg_posts

    total_comments = sum(p.total_comments for p in posts)
    pos_comments = sum(p.positive_count for p in posts)
    neg_comments = sum(p.negative_count for p in posts)
    neu_comments = total_comments - pos_comments - neg_comments

    neg_ratio = neg_comments / max(1, total_comments)
    if neg_ratio >= 0.5:
        risk_score = min(100, 50 + neg_ratio * 50)
        risk_level = "CRITICAL" if neg_ratio >= 0.7 else "HIGH"
    elif neg_ratio >= 0.25:
        risk_score = 25 + neg_ratio * 50
        risk_level = "MEDIUM"
    else:
        risk_score = neg_ratio * 40
        risk_level = "LOW"

    win = _page_comment_window_stats(db, page_id, hours=24)
    return {
        "total_posts": total,
        "total_comments": total_comments,
        "positive_posts": pos_posts,
        "negative_posts": neg_posts,
        "neutral_posts": neu_posts,
        "positive_comments": pos_comments,
        "negative_comments": neg_comments,
        "neutral_comments": neu_comments,
        "risk_score": round(risk_score, 1),
        "risk_level": risk_level,
        **win,
    }


def _recent_page_monitor_alert_for_post(
    s: Session, user_id: int, post_url: str, hours: float
) -> Alert | None:
    if not post_url or not user_id:
        return None
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    rows = (
        s.query(Alert)
        .filter(Alert.user_id == user_id)
        .filter(Alert.alert_type == "page_monitor_negative")
        .filter(Alert.created_at >= cutoff)
        .order_by(Alert.created_at.desc())
        .limit(40)
        .all()
    )
    for a in rows:
        if post_url in (a.message or ""):
            return a
    return None


def _alert_severity_rank(sev: str | None) -> int:
    return {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}.get((sev or "").upper(), 0)


def _should_emit_spike_alert(prev: Alert | None, new_ratio: float, new_severity: str) -> bool:
    """True = được phép tạo cảnh báo lặp (leo thang hoặc chưa có bản trước trong cửa sổ)."""
    if not prev:
        return True
    delta = float(getattr(settings, "PAGE_MONITOR_ALERT_ESCALATE_NEG_RATIO", 0.1) or 0.1)
    old_r = float(prev.negative_ratio or 0.0)
    if new_ratio >= old_r + delta:
        return True
    if _alert_severity_rank(new_severity) > _alert_severity_rank(prev.severity):
        return True
    return False


def check_and_alert(page_id: int, post_id: int) -> None:
    """
    Tạo cảnh báo + notification nếu bài có tỷ lệ BL tiêu cực cao (spike).
    Tránh spam: tối đa một cảnh báo / cửa sổ giờ cho cùng URL bài, trừ khi tỷ lệ tiêu cực leo thang rõ.
    Dùng session riêng — tránh lỗi ORM (UPDATE 0 row) làm hỏng session quét chính.
    """
    from backend.database import SessionLocal

    s = SessionLocal()
    try:
        page = s.get(MonitoredPage, page_id)
        row = s.get(MonitoredPost, post_id)
        if not page or not row:
            return
        total = row.total_comments or 0
        neg_ratio = row.negative_count / max(1, total)
        min_samples = max(5, int(getattr(settings, "PAGE_MONITOR_ALERT_MIN_COMMENTS", 12)))

        should_alert = False
        severity = "MEDIUM"
        message = ""

        if total >= min_samples and neg_ratio >= 0.35:
            should_alert = True
            severity = "CRITICAL" if neg_ratio >= 0.7 else "HIGH" if neg_ratio >= 0.5 else "MEDIUM"
            message = (
                f"Bài viết trên {page.name} có tỷ lệ bình luận tiêu cực cao: "
                f"{row.negative_count}/{total} (~{neg_ratio * 100:.0f}%). "
                f"URL: {row.post_url}"
            )
        elif 10 <= total < min_samples and neg_ratio >= 0.55:
            should_alert = True
            severity = "MEDIUM"
            message = (
                f"[Mẫu nhỏ] Bài trên {page.name}: {row.negative_count}/{total} bình luận tiêu cực "
                f"(~{neg_ratio * 100:.0f}%). Nên kiểm tra thêm. URL: {row.post_url}"
            )
        elif (row.sentiment or "") == "negative" and total >= 8 and neg_ratio >= 0.4:
            should_alert = True
            severity = "MEDIUM"
            message = (
                f"Bài viết trên {page.name} có sắc thái tiêu cực và nhiều phản hồi tiêu cực "
                f"({row.negative_count}/{total}). URL: {row.post_url}"
            )

        if not should_alert:
            return

        cooldown_h = float(getattr(settings, "PAGE_MONITOR_ALERT_COOLDOWN_HOURS", 6) or 6)
        prev_alert = _recent_page_monitor_alert_for_post(s, page.user_id, row.post_url or "", cooldown_h)
        if prev_alert and not _should_emit_spike_alert(prev_alert, neg_ratio, severity):
            return

        action = build_post_action_recommendation(
            row.positive_count or 0,
            row.negative_count or 0,
            row.neutral_count or 0,
        )
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        clip_title = (row.author_name or "Bài viết")[:80]
        message = (
            f"{message}\n\nThời điểm: {ts}\nVideo/tiêu đề: {clip_title}\n\n{action}"
        )
        meta = {
            "monitor_page_id": int(page.id),
            "monitor_post_id": int(post_id),
            "post_url": (row.post_url or "")[:500],
            "channel_label": (page.name or "")[:200],
            "youtube_video_id": (row.fb_post_id or "")[:20] if (page.page_type or "").lower() == "youtube" else None,
            "kind": (
                "youtube_video"
                if (page.page_type or "").lower() == "youtube" and (row.fb_post_id or "")
                else "page_monitor_post"
            ),
        }
        message = f'{message}\n__ALERT_META__ {_alert_json.dumps(meta, ensure_ascii=False)}'

        s.add(
            Alert(
                user_id=page.user_id,
                alert_type="page_monitor_negative",
                severity=severity,
                message=message,
                negative_ratio=neg_ratio,
                risk_score=row.risk_score,
            )
        )
        s.add(
            Notification(
                user_id=page.user_id,
                notification_type="alert",
                severity=severity.lower(),
                title=f"Spike tiêu cực — {page.name[:48]}",
                message=message,
            )
        )
        s.flush()
        try:
            s.refresh(row)
        except Exception:
            pass
        if not getattr(row, "is_alerted", False):
            res = s.execute(
                update(MonitoredPost)
                .where(MonitoredPost.id == post_id, MonitoredPost.is_alerted.is_(False))
                .values(is_alerted=True)
            )
            if res.rowcount != 1:
                s.rollback()
                logger.warning(
                    "[PAGE-MONITOR] Bỏ qua cảnh báo (post id=%s không cập nhật được, rowcount=%s)",
                    post_id,
                    res.rowcount,
                )
                return
        s.commit()
        try:
            from backend.api.ws_events import send_ws_sync

            send_ws_sync(
                page.user_id,
                {
                    "type": "alert_created",
                    "kind": "page_monitor_negative",
                    "title": (f"MXH/YouTube · {page.name}"[:200]),
                    "post_id": post_id,
                    "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                },
            )
        except Exception:
            pass
        logger.info(
            "Alert created for post %s on page '%s' (neg=%.0f%%)",
            post_id,
            page.name,
            neg_ratio * 100,
        )
    except Exception as e:
        try:
            s.rollback()
        except Exception:
            pass
        logger.warning("[PAGE-MONITOR] check_and_alert post id=%s: %s", post_id, e)
    finally:
        s.close()
