"""
Smart URL Analyzer — paste any URL, select platform, get instant AI-powered analysis.

Supports: Facebook, YouTube, News (VnExpress/Dantri/TuoiTre/ThanhNien), general web.
Returns: title, summary, sentiment, emotion, keywords, comments analysis,
         AI trend summary, recommendations.
"""
import logging
import os
import json
import random
import time
import re
import html as html_lib
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Optional, List, Any
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.auth import get_current_active_user
from backend.config import settings
from backend.database import SessionLocal, get_db
from backend.models import User, UrlAnalysisHistory
from backend.utils.ai_service import analyze_sentiment_async
from backend.utils.crawl4ai_runner import (
    crawl4ai_url,
    crawl_facebook_mobile,
    Crawl4aiError,
    expand_facebook_share_url,
)
from backend.utils.text_processing import (
    clean_article_text,
    clean_facebook_article_text,
    extract_keywords,
    extract_negative_sentences,
)
from backend.utils.url_media_heuristics import extract_caption_from_og_title, extract_url_media
from backend.utils.news_article_flow import extract_article_flow_from_html
from backend.services.crawl_service import summarize_article_content
from backend.services.llm_service import (
    generate_ai_summary,
    generate_structured_url_analysis,
    gemini_generate_simple,
    resolve_gemini_api_key,
)
from backend.services.ml_service import ml_service
from backend.services.ai_insight_service import score_content_risk, suggested_actions_for_risk, draft_reply
from backend.services.comment_service import (
    crawl_facebook_comments,
    crawl_facebook_comments_from_html,
    crawl_tuoitre_comments,
    crawl_vnexpress_comments,
    crawl_dantri_comments,
    crawl_thanhnien_comments,
    extract_comments_from_content,
    is_fb_login_placeholder_text,
    _is_fb_login_wall_content,
    merge_facebook_comment_lists,
)
from backend.services.social_adapter_service import (
    extract_social_comments_from_markdown,
    extract_social_content_preview,
    merge_url_social_comments,
    normalize_url_social_bundle,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analyze-url", tags=["URL Analyzer"])


class UrlAnalyzeRequest(BaseModel):
    url: str
    platform: str = "auto"
    max_chars: int = 6000
    # Số bình luận tối đa đưa vào phân tích / hiển thị (parser vẫn cố lấy nhiều hơn từ markdown)
    max_comments: int = Field(default=10, ge=1, le=300)


class UrlAnalyzeResult(BaseModel):
    success: bool = True
    crawl_status: str = "success"
    message: Optional[str] = None
    url: str
    title: str
    content_preview: str
    ai_summary: Optional[str] = None
    sentiment: str
    sentiment_score: float
    emotion: Optional[str] = None
    keywords: List[str] = []
    negative_sentences: List[str] = []
    source_type: str = "web"
    youtube_meta: Optional[dict[str, Any]] = None
    facebook_meta: Optional[dict[str, Any]] = None
    comments: Optional[List[dict[str, Any]]] = None
    comments_sentiment_summary: Optional[dict[str, Any]] = None
    comments_meta: Optional[dict[str, Any]] = None
    ai_trend_summary: Optional[str] = None
    ai_recommendation: Optional[str] = None
    risk_level: Optional[str] = None
    risk_score: Optional[float] = None
    notable_comments: Optional[List[dict[str, Any]]] = None
    negative_alert: Optional[str] = None
    comment_insights: Optional[dict[str, Any]] = None
    source_info: Optional[dict[str, Any]] = None
    content: Optional[dict[str, Any]] = None
    article: Optional[dict[str, Any]] = None
    media: Optional[List[dict[str, Any]]] = None
    metrics: Optional[dict[str, Any]] = None
    ai_analysis: Optional[dict[str, Any]] = None
    data_quality: Optional[dict[str, Any]] = None
    history_id: Optional[int] = None


class UrlHistoryBulkDelete(BaseModel):
    ids: List[int] = Field(default_factory=list)


def _narrow_fb_markdown_by_canonical(
    markdown: str,
    canonical_url: str,
    fb_post_links: list[str] | None,
) -> str:
    """Cắt markdown quanh dòng chứa permalink / story_fbid để bớt nhiễu feed."""
    if not markdown or len(markdown) < 600:
        return markdown
    hints: list[str] = []
    for raw in [canonical_url, *(fb_post_links or [])]:
        if not raw:
            continue
        pu = urlparse(raw.split("#")[0])
        if pu.path and len(pu.path) > 2:
            hints.append(pu.path)
        qs = parse_qs(pu.query)
        if qs.get("story_fbid"):
            hints.append(qs["story_fbid"][0])
        if qs.get("fbid"):
            hints.append(qs["fbid"][0])
    hints = list(dict.fromkeys([h for h in hints if h and len(str(h)) > 3]))
    if not hints:
        return markdown
    lines = markdown.splitlines()
    best_i: int | None = None
    for i, line in enumerate(lines):
        low = line.lower()
        for h in hints:
            hs = str(h).lower()
            if hs in low:
                best_i = i
                break
        if best_i is not None:
            break
    if best_i is None:
        return markdown
    start = max(0, best_i - 10)
    end = min(len(lines), best_i + 160)
    sliced = "\n".join(lines[start:end])
    return sliced if len(sliced.strip()) > 250 else markdown


def _detect_source_type(url: str, platform: str) -> str:
    if platform and platform != "auto":
        return platform
    lower = (url or "").lower()
    if "youtube.com" in lower or "youtu.be" in lower:
        return "youtube"
    if "facebook.com" in lower or "fb.com" in lower:
        return "facebook"
    if "tiktok.com" in lower:
        return "tiktok"
    if "instagram.com" in lower:
        return "instagram"
    for host in ("vnexpress.net", "tuoitre.vn", "dantri.com.vn", "thanhnien.vn", "cafef.vn", "vietnamnet.vn"):
        if host in lower:
            return "news"
    return "web"


def _strip_news_site_suffix(title: str) -> str:
    t = (title or "").strip()
    if not t:
        return t
    for suf in (
        " - Tuổi Trẻ Online",
        " - Tuoi Tre Online",
        " | Tuổi Trẻ Online",
        " - VnExpress.net",
        " - VnExpress",
        " | VnExpress",
        " - Dân trí",
        " | Dân trí",
    ):
        if t.endswith(suf):
            t = t[: -len(suf)].strip()
    return t


def _first_markdown_heading(markdown: str) -> str:
    if not markdown:
        return ""
    for ln in markdown.splitlines():
        s = ln.strip()
        if s.startswith("#"):
            return re.sub(r"^#+\s*", "", s).strip()[:400]
    return ""


def _resolve_news_style_title(*, page_title: str, url: str, raw_html: str, full_markdown: str) -> str:
    """Khi crawler trả title = URL, lấy og:title / H1 markdown."""
    t = (page_title or "").strip() or url
    if t != url and not t.lower().startswith("http://") and not t.lower().startswith("https://"):
        return t
    og = extract_caption_from_og_title(raw_html or "")
    if og:
        return _strip_news_site_suffix(og)
    mh = _first_markdown_heading(full_markdown)
    if mh:
        return mh
    return t


def _build_comment_summary(comments: list[dict]) -> dict:
    total = len(comments)
    pos = sum(1 for c in comments if c.get("sentiment") == "positive")
    neg = sum(1 for c in comments if c.get("sentiment") == "negative")
    neu = total - pos - neg
    return {
        "total": total,
        "positive": pos,
        "negative": neg,
        "neutral": neu,
        "positive_ratio": round(pos / max(1, total) * 100, 1),
        "negative_ratio": round(neg / max(1, total) * 100, 1),
        "neutral_ratio": round(neu / max(1, total) * 100, 1),
    }


def _safe_json_dumps(value: Any, max_chars: int = 120000) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        text = "{}"
    return text[:max_chars]


def _split_summary_sentences(text: str, limit: int = 4) -> list[str]:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    parts = [p.strip(" -•") for p in re.split(r"(?<=[.!?])\s+", clean) if len(p.strip()) > 8]
    return parts[:limit] if parts else [clean[:280]]


def _extract_key_points(title: str, content: str, limit: int = 5) -> list[str]:
    text = re.sub(r"\s+", " ", (content or "").strip())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 45]
    points = []
    if title:
        points.append(title.strip())
    for s in sentences:
        if s not in points:
            points.append(s)
        if len(points) >= limit:
            break
    return points[:limit]


def _extract_metrics_from_payload(source_type: str, data: dict | None, comments_total: int) -> dict[str, Any]:
    metrics = {"likes": None, "comments": comments_total, "shares": None, "views": None, "saves": None}
    if source_type == "youtube" and data:
        metrics.update({
            "likes": data.get("like_count"),
            "comments": data.get("comment_count") or comments_total,
            "views": data.get("view_count"),
        })
    return metrics


def _data_quality_status(crawl_status: str, content_text: str, comments: list[dict], media: list[dict], source_type: str) -> dict[str, Any]:
    missing = []
    if len((content_text or "").strip()) < 80:
        missing.append("main_content")
    if not comments:
        missing.append("comments")
    if not media and source_type in {"facebook", "instagram", "tiktok", "youtube"}:
        missing.append("media")
    if crawl_status not in {"success", "partial"}:
        status = "failed"
    elif "main_content" in missing:
        status = "missing_content"
    elif missing:
        status = "partial"
    else:
        status = "complete"
    tier = {"complete": "good", "partial": "partial", "missing_content": "partial", "failed": "poor"}.get(status, "partial")
    return {
        "status": status,
        "tier": tier,
        "missing": missing,
        "failure_reason": None,
        "message": (
            "Dữ liệu đầy đủ để phân tích."
            if status == "complete"
            else "Dữ liệu chỉ một phần; hệ thống không suy đoán phần thiếu."
        ),
    }


_FB_BLOCKED_TERMS = (
    "log in",
    "sign up",
    "forgot password",
    "create new account",
    "đăng nhập",
    "đăng ký",
    "quên mật khẩu",
    "tạo tài khoản mới",
    "facebook lite",
    "messenger",
    "meta ©",
    "checkpoint",
    "login",
)

_FB_TECHNICAL_NOISE_TERMS = (
    "data:image/svg",
    "%3csvg",
    "%3cpath",
    "radialgradient",
    "lineargradient",
    "gradientunits",
    "stop-color",
    "fill-opacity",
    "paint0_",
    "paint1_",
    "paint2_",
    "xmlns",
    "viewbox",
)


def _clean_fb_preview_title(title: str) -> str:
    text = html_lib.unescape((title or "").strip())
    text = re.sub(r"^\(\d+\)\s*", "", text).strip()
    text = re.sub(r"\s*\|\s*Facebook\s*$", "", text, flags=re.I).strip()
    text = re.sub(r"\s+", " ", text)
    if not text or text.lower() in {"facebook", "log in to facebook"}:
        return ""
    return text[:500]


def _extract_fb_preview_title(raw_html: str, fallback: str = "") -> str:
    blob = raw_html or ""
    for pat in (
        r"<title[^>]*>(.*?)</title>",
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
        r'<meta[^>]+name=["\']twitter:title["\'][^>]+content=["\']([^"\']+)["\']',
    ):
        m = re.search(pat, blob, re.I | re.S)
        if m:
            cleaned = _clean_fb_preview_title(re.sub(r"<[^>]+>", " ", m.group(1)))
            if cleaned:
                return cleaned
    return _clean_fb_preview_title(fallback)


def _facebook_page_type(raw_html: str, markdown: str, final_url: str) -> str:
    blob = f"{final_url}\n{raw_html[:30000]}\n{markdown[:12000]}".lower()
    if "checkpoint" in blob or "/checkpoint/" in blob:
        return "checkpoint"
    blocked_hits = sum(1 for term in _FB_BLOCKED_TERMS if term in blob)
    post_hints = sum(1 for term in ("story_fbid", "/posts/", "comment_id=", "permalink.php", "aria-posinset") if term in blob)
    if blocked_hits >= 4 and post_hints <= 1:
        return "login_or_blocked"
    if "/share/" in (final_url or "").lower():
        return "share_wrapper"
    if post_hints >= 2:
        return "post_like"
    return "unknown"


def _fb_text_noise_reasons(text: str) -> list[str]:
    value = (text or "").strip()
    if not value:
        return ["empty_main_content"]
    low = value.lower()
    reasons: list[str] = []
    if len(value) < 80:
        reasons.append("too_short")
    tech_hits = sum(1 for term in _FB_TECHNICAL_NOISE_TERMS if term in low)
    if tech_hits >= 2:
        reasons.append("technical_svg_or_encoded_noise")
    encoded_chars = sum(value.count(ch) for ch in ("%3c", "%20", "\\u", "&amp;", "{", "}", "<", ">"))
    if encoded_chars >= 12 or (len(value) > 0 and encoded_chars / max(1, len(value)) > 0.035):
        reasons.append("encoded_or_tracking_noise")
    blocked_hits = sum(1 for term in _FB_BLOCKED_TERMS if term in low)
    if blocked_hits >= 3 and len(value) < 1200:
        reasons.append("login_or_blocked_text")
    action_hits = sum(1 for term in ("like", "comment", "share", "thích", "bình luận", "chia sẻ", "phù hợp nhất") if term in low)
    natural_sentences = re.findall(r"[A-ZÀ-Ỵa-zà-ỵ0-9][^.!?\n]{35,}[.!?…]", value)
    words = re.findall(r"[A-Za-zÀ-Ỵà-ỵ0-9]{2,}", value)
    if action_hits >= 5 and len(natural_sentences) < 2:
        reasons.append("mostly_facebook_actions")
    if len(words) < 18:
        reasons.append("not_enough_natural_words")
    if value.count("http") >= 3 and len(value) < 1500:
        reasons.append("mostly_links")
    return reasons


def _is_usable_fb_main_content(text: str) -> bool:
    reasons = set(_fb_text_noise_reasons(text))
    hard_fail = {
        "empty_main_content",
        "too_short",
        "technical_svg_or_encoded_noise",
        "encoded_or_tracking_noise",
        "login_or_blocked_text",
        "mostly_facebook_actions",
        "not_enough_natural_words",
        "mostly_links",
    }
    return not reasons.intersection(hard_fail)


def _is_usable_fb_comment_text(text: str) -> bool:
    value = (text or "").strip()
    if len(value) < 2:
        return False
    low = value.lower()
    if any(term in low for term in _FB_TECHNICAL_NOISE_TERMS):
        return False
    if value.count("%3C") + value.count("%20") + value.count("\\u") >= 4:
        return False
    if sum(1 for term in _FB_BLOCKED_TERMS if term in low) >= 2:
        return False
    return True


def _facebook_poor_quality_response(
    *,
    page_type: str,
    reasons: list[str],
    preview_title: str,
    original_url: str,
    final_url: str,
) -> dict[str, Any]:
    missing = ["main_content"]
    message = (
        "Không trích xuất được nội dung chính của bài Facebook. Có thể Facebook yêu cầu đăng nhập, "
        "bài bị giới hạn quyền xem hoặc crawler bị chặn."
    )
    if preview_title:
        message += " Hệ thống chỉ lấy được tiêu đề/preview, chưa có phần thân bài đầy đủ."
    rc = list(dict.fromkeys(reasons or ["facebook_main_content_unavailable"]))
    return {
        "status": "poor",
        "tier": "poor",
        "missing": missing,
        "message": message,
        "reason_codes": rc,
        "failure_reason": _fb_failure_reason_from_quality(page_type, rc),
        "page_type": page_type,
        "original_url": original_url,
        "final_url": final_url,
        "suggestions": [
            "Thử dùng link bài viết Facebook canonical thay vì link /share/p/.",
            "Kiểm tra bài viết có đang public hay yêu cầu đăng nhập không.",
            "Cập nhật FACEBOOK_COOKIE hoặc FACEBOOK_STORAGE_STATE nếu cần crawl nội dung sau lớp đăng nhập.",
            "Thử crawl lại sau vài phút nếu Facebook đang giới hạn truy cập.",
        ],
    }


def _fb_failure_reason_from_quality(page_type: str | None, reason_codes: list[str]) -> str:
    low_pt = (page_type or "").lower()
    codes = [c.lower() for c in (reason_codes or [])]
    if low_pt == "checkpoint":
        return "blocked"
    if low_pt == "login_or_blocked":
        return "login_required"
    if "technical_svg_or_encoded_noise" in codes or "encoded_or_tracking_noise" in codes:
        return "parser_failed"
    if "empty_main_content" in codes:
        return "no_content"
    return "needs_cookie"


def _extract_fb_og_description(raw_html: str) -> str:
    if not raw_html or len(raw_html) < 80:
        return ""
    for pat in (
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
    ):
        m = re.search(pat, raw_html[:800000], re.I | re.S)
        if m:
            txt = html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
            txt = re.sub(r"\s+", " ", txt)
            if len(txt) >= 20 and not txt.lower().startswith("facebook"):
                return txt[:4000]
    return ""


def _extract_fb_engagement_from_html(raw_html: str) -> dict[str, Any]:
    """Best-effort reactions/comments/shares from embedded JSON (Facebook varies by rollout)."""
    out: dict[str, Any] = {"likes": None, "comments_count_hint": None, "shares": None, "views": None}
    blob = raw_html[:1200000] if raw_html else ""
    if not blob:
        return out
    for pat, key in (
        (r'"comment_count"\s*:\s*(\d+)', "comments_count_hint"),
        (r'"commentsCount"\s*:\s*(\d+)', "comments_count_hint"),
        (r'"comment_count"\s*:\s*"(\d+)"', "comments_count_hint"),
        (r'"reaction_count"\s*:\s*(\d+)', "likes"),
        (r'"reactions_count"\s*:\s*(\d+)', "likes"),
        (r'"share_count"\s*:\s*(\d+)', "shares"),
        (r'"shareCount"\s*:\s*(\d+)', "shares"),
    ):
        m = re.search(pat, blob, re.I)
        if m and out.get(key) is None:
            try:
                val = int(m.group(1))
                out[key] = val
            except ValueError:
                pass
    return out


def _platform_type_for_response(source_type: str) -> str:
    return {
        "facebook": "facebook",
        "instagram": "instagram",
        "tiktok": "tiktok",
        "news": "news",
        "youtube": "youtube",
        "web": "generic_web",
    }.get((source_type or "").lower(), "unknown")


def _normalize_url_comment_row(c: dict[str, Any], idx: int) -> dict[str, Any]:
    text = (c.get("comment_text") or c.get("text") or "").strip()
    author = (c.get("username") or c.get("author_name") or "").strip() or "Ẩn danh"
    cid = c.get("id") or c.get("comment_id")
    created = c.get("created_at")
    if hasattr(created, "isoformat"):
        created_at_str = created.isoformat()
    elif isinstance(created, str):
        created_at_str = created
    else:
        created_at_str = None
    return {
        "id": str(cid) if cid is not None else f"c-{idx}",
        "author_name": author,
        "author_url": c.get("author_url"),
        "text": text,
        "created_at": created_at_str,
        "like_count": int(c.get("like_count") or 0),
        "reply_count": int(c.get("reply_count") or 0),
        "sentiment": c.get("sentiment"),
        "sentiment_score": c.get("sentiment_score"),
        "source": c.get("source"),
        "article_url": c.get("article_url"),
    }


def _merge_fb_metrics(base: dict[str, Any], html_hints: dict[str, Any], parsed_comment_count: int) -> dict[str, Any]:
    m = dict(base or {})
    if html_hints.get("likes") is not None:
        m["likes"] = html_hints["likes"]
    if html_hints.get("shares") is not None:
        m["shares"] = html_hints["shares"]
    if html_hints.get("comments_count_hint") is not None:
        m["comments"] = max(int(html_hints["comments_count_hint"]), int(m.get("comments") or 0), parsed_comment_count)
    elif m.get("comments") is None:
        m["comments"] = parsed_comment_count
    return m


def _build_public_reaction(comments: list[dict], stats: dict | None) -> dict[str, Any]:
    if not comments or not stats:
        return {
            "summary": "Chưa có bình luận đủ để phân tích phản ứng công chúng.",
            "groups": [],
            "notable_comments": [],
        }
    dominant = "trung lập"
    if stats.get("negative", 0) > max(stats.get("positive", 0), stats.get("neutral", 0)):
        dominant = "tiêu cực"
    elif stats.get("positive", 0) > max(stats.get("negative", 0), stats.get("neutral", 0)):
        dominant = "tích cực"
    groups = [
        f"Nhóm tích cực: {stats.get('positive', 0)} bình luận",
        f"Nhóm trung lập/hỏi thêm: {stats.get('neutral', 0)} bình luận",
        f"Nhóm tiêu cực/phản đối: {stats.get('negative', 0)} bình luận",
    ]
    notable = sorted(
        comments,
        key=lambda c: (int(c.get("like_count") or 0), int(c.get("reply_count") or 0)),
        reverse=True,
    )[:3]
    return {
        "summary": f"Dư luận nhìn chung nghiêng về {dominant}. Chi tiết phân bổ xem trên biểu đồ.",
        "groups": groups,
        "notable_comments": notable,
    }


def _extract_claims_to_check(content: str) -> list[dict[str, str]]:
    claims = []
    for s in _extract_key_points("", content, limit=8):
        low = s.lower()
        if any(k in low for k in ("cho rằng", "khẳng định", "tố", "bị", "sẽ", "đã", "%", "tỷ", "triệu", "nguyên nhân")):
            claims.append({"claim": s[:240], "status": "needs_verification", "note": "Cần kiểm chứng bằng nguồn độc lập trước khi sử dụng để phản hồi."})
        if len(claims) >= 5:
            break
    return claims


def _comment_sentiment_overview(comments_summary: dict | None) -> dict[str, Any]:
    if not comments_summary or not comments_summary.get("total"):
        return {
            "dominant": "neutral",
            "note": "Chưa có bình luận đủ để tổng hợp sắc thái.",
        }
    total = max(1, int(comments_summary.get("total") or 1))
    pos = int(comments_summary.get("positive") or 0)
    neg = int(comments_summary.get("negative") or 0)
    neu = int(comments_summary.get("neutral") or max(0, total - pos - neg))
    dominant = "neutral"
    if neg >= pos and neg >= neu:
        dominant = "negative"
    elif pos >= neg and pos >= neu:
        dominant = "positive"
    return {
        "dominant": dominant,
        "positive_ratio": round(pos / total * 100, 1),
        "negative_ratio": round(neg / total * 100, 1),
        "neutral_ratio": round(neu / total * 100, 1),
        "sample_size": total,
    }


def _audience_impact(risk_level: str, source_type: str, sentiment: str) -> list[dict[str, str]]:
    audiences = ["khách hàng", "cộng đồng", "truyền thông"]
    if source_type in {"news", "web"}:
        audiences.append("đối tác")
    if risk_level in {"HIGH", "CRITICAL"}:
        audiences.extend(["nhân viên", "nhà quản lý"])
    return [
        {
            "audience": a,
            "impact": (
                "cần theo dõi sát vì nội dung có thể ảnh hưởng nhận thức hoặc niềm tin"
                if risk_level in {"HIGH", "CRITICAL"} or sentiment == "negative"
                else "tác động hiện chưa cao, tiếp tục theo dõi thêm"
            ),
        }
        for a in dict.fromkeys(audiences)
    ][:5]


def _build_ai_analysis(
    *,
    title: str,
    content_text: str,
    comments: list[dict],
    comments_summary: dict | None,
    sentiment: str,
    sentiment_score: float,
    emotion: str | None,
    risk_level: str,
    risk_score: float,
    risk_reasons: list[str],
    ai_summary: str | None,
    recommendation: str | None,
    insufficient_data: bool | None = None,
    metadata_preview: str | None = None,
    source_type: str = "web",
) -> dict[str, Any]:
    insufficient = bool(insufficient_data) if insufficient_data is not None else len((content_text or "").strip()) < 80
    if insufficient:
        if metadata_preview:
            summary = (
                f"Dữ liệu hiện có chỉ cho thấy tiêu đề/preview: \"{metadata_preview[:260]}\". "
                "Chưa đủ dữ liệu để tóm tắt nội dung chính."
            )
        else:
            summary = "Chưa đủ dữ liệu để tóm tắt nội dung chính."
    else:
        summary = ai_summary or summarize_article_content(title, content_text)
    actions = suggested_actions_for_risk(risk_level, (comments_summary or {}).get("negative_ratio", 0) / 100)
    if insufficient:
        actions = [
            "Không dùng kết quả này làm kết luận truyền thông vì thiếu nội dung chính.",
            "Thử crawl lại bằng link canonical hoặc cập nhật session/cookie Facebook nếu bài yêu cầu đăng nhập.",
            "Chỉ xem tiêu đề/preview như dữ liệu tham khảo một phần.",
        ]
    elif recommendation:
        actions = [line.strip("•- ") for line in recommendation.splitlines() if line.strip()][:3] or actions
    if insufficient:
        reply = {
            "should_reply_publicly": False,
            "draft": "",
            "warning": "Chưa nên soạn phản hồi vì hệ thống chưa lấy được nội dung chính của bài.",
        }
        reply_drafts_by_tone: dict[str, Any] = {}
    else:
        reply_ctx = "\n".join(
            [title or "", content_text[:1200], *(str(c.get("comment_text") or "") for c in comments[:5])]
        )
        reply = draft_reply(reply_ctx, risk_level=risk_level)
        reply_drafts_by_tone = {
            tone: draft_reply(reply_ctx, tone=tone, risk_level=risk_level)
            for tone in ("professional", "empathetic", "neutral", "explain", "apology")
        }
    return {
        "insufficient_data": insufficient,
        "executive_summary": summary[:900] if summary else "",
        "summary": summary,
        "summary_lines": _split_summary_sentences(summary, limit=4),
        "key_points": ([metadata_preview] if insufficient and metadata_preview else _extract_key_points(title, content_text, limit=5)),
        "sentiment": {"label": sentiment, "score": sentiment_score, "scope": "main_content"},
        "sentiment_comments": _comment_sentiment_overview(comments_summary),
        "emotion": emotion or "neutral",
        "risk_level": risk_level,
        "risk_score": risk_score,
        "risk_reason": risk_reasons,
        "public_reaction": _build_public_reaction(comments, comments_summary),
        "suggested_actions": actions,
        "suggested_reply": reply,
        "reply_drafts_by_tone": reply_drafts_by_tone,
        "claims_to_check": _extract_claims_to_check(content_text),
        "audience_impact": _audience_impact(risk_level, source_type, sentiment),
        "follow_up_questions": [
            "Bài này có rủi ro cao không?",
            "Tôi nên phản hồi thế nào?",
            "Bình luận đang phản ứng tiêu cực ở điểm nào?",
        ],
    }


def _history_to_dict(row: UrlAnalysisHistory, include_response: bool = False) -> dict[str, Any]:
    out = {
        "id": row.id,
        "url": row.url,
        "title": row.title,
        "content_preview": row.content_preview,
        "platform": row.platform,
        "source_name": row.source_name,
        "crawl_status": row.crawl_status,
        "data_quality": row.data_quality,
        "sentiment": row.sentiment,
        "risk_level": row.risk_level,
        "risk_score": row.risk_score,
        "summary": row.summary,
        "analyzed_at": row.analyzed_at,
        "updated_at": row.updated_at,
    }
    if include_response:
        try:
            out["response"] = json.loads(row.response_json or "{}")
        except Exception:
            out["response"] = None
    return out


def _persist_url_history(user_id: int, result: UrlAnalyzeResult) -> int | None:
    """
    Ghi SQLite trên session riêng + retry — tránh OperationalError locked khi request dài
    hoặc job nền đang commit song song trên cùng file reputa.db.
    """
    canonical = (result.url or "").strip().rstrip("/")
    max_attempts = 12
    for attempt in range(max_attempts):
        db: Session | None = None
        try:
            db = SessionLocal()
            row = db.query(UrlAnalysisHistory).filter(
                UrlAnalysisHistory.user_id == user_id,
                UrlAnalysisHistory.canonical_url == canonical,
            ).first()
            if not row:
                row = UrlAnalysisHistory(user_id=user_id, url=result.url, canonical_url=canonical)
                db.add(row)
            row.url = result.url
            row.title = result.title[:1000] if result.title else None
            row.content_preview = result.content_preview[:2000] if result.content_preview else None
            row.platform = result.source_type
            row.source_name = (result.source_info or {}).get("source_name") if result.source_info else None
            row.crawl_status = result.crawl_status
            row.data_quality = (result.data_quality or {}).get("status") if result.data_quality else None
            row.sentiment = result.sentiment
            row.sentiment_score = result.sentiment_score
            row.emotion_label = result.emotion
            row.risk_level = result.risk_level
            row.risk_score = result.risk_score
            row.summary = ((result.ai_analysis or {}).get("summary") or result.ai_summary or "")[:2000]
            row.metrics_json = _safe_json_dumps(result.metrics or {}, max_chars=12000)
            row.ai_analysis_json = _safe_json_dumps(result.ai_analysis or {}, max_chars=50000)
            row.response_json = _safe_json_dumps(result.model_dump(), max_chars=120000)
            row.analyzed_at = datetime.utcnow()
            db.commit()
            db.refresh(row)
            return int(row.id)
        except OperationalError as exc:
            if db:
                try:
                    db.rollback()
                except Exception:
                    pass
            orig = str(getattr(exc, "orig", exc) or exc).lower()
            if attempt < max_attempts - 1 and ("locked" in orig or "busy" in orig):
                time.sleep(0.06 * (1.6**attempt) + random.uniform(0, 0.07))
                continue
            logger.warning("Persist URL analysis history failed: %s", exc)
            return None
        except Exception as exc:
            if db:
                try:
                    db.rollback()
                except Exception:
                    pass
            logger.warning("Persist URL analysis history failed: %s", exc)
            return None
        finally:
            if db is not None:
                try:
                    db.close()
                except Exception:
                    pass
    return None


@router.get("/history")
async def list_url_analysis_history(
    q: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    sentiment: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    days: Optional[int] = Query(None, ge=1, le=365, description="Chỉ bản ghi trong N ngày gần đây (theo analyzed_at)"),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = db.query(UrlAnalysisHistory).filter(UrlAnalysisHistory.user_id == current_user.id)
    if days is not None:
        start = datetime.utcnow() - timedelta(days=days)
        query = query.filter(UrlAnalysisHistory.analyzed_at >= start)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((UrlAnalysisHistory.url.like(like)) | (UrlAnalysisHistory.title.like(like)))
    if platform and platform != "all":
        query = query.filter(UrlAnalysisHistory.platform == platform)
    if sentiment and sentiment != "all":
        query = query.filter(UrlAnalysisHistory.sentiment == sentiment)
    if risk_level and risk_level != "all":
        query = query.filter(UrlAnalysisHistory.risk_level == risk_level)
    if status and status != "all":
        query = query.filter(UrlAnalysisHistory.crawl_status == status)
    total = query.count()
    rows = query.order_by(UrlAnalysisHistory.analyzed_at.desc(), UrlAnalysisHistory.id.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [_history_to_dict(r) for r in rows]}


@router.get("/history/{history_id}")
async def get_url_analysis_history(
    history_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    row = db.query(UrlAnalysisHistory).filter(
        UrlAnalysisHistory.id == history_id,
        UrlAnalysisHistory.user_id == current_user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch sử phân tích URL")
    return _history_to_dict(row, include_response=True)


@router.delete("/history/{history_id}")
async def delete_url_analysis_history_item(
    history_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    row = db.query(UrlAnalysisHistory).filter(
        UrlAnalysisHistory.id == history_id,
        UrlAnalysisHistory.user_id == current_user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch sử phân tích URL")
    db.delete(row)
    db.commit()
    return {"ok": True, "deleted_id": history_id}


@router.delete("/history")
async def delete_url_analysis_history_bulk(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    delete_all: bool = Query(False),
    payload: UrlHistoryBulkDelete | None = Body(None),
):
    """Xóa theo danh sách id hoặc delete_all để xóa toàn bộ lịch sử của user."""
    base = db.query(UrlAnalysisHistory).filter(UrlAnalysisHistory.user_id == current_user.id)
    if delete_all:
        n_deleted = base.delete(synchronize_session=False)
        db.commit()
        return {"ok": True, "deleted": int(n_deleted or 0)}
    ids = list(dict.fromkeys((payload or UrlHistoryBulkDelete()).ids))
    if not ids:
        raise HTTPException(status_code=400, detail="Thiếu ids hoặc dùng delete_all=true để xóa tất cả.")
    deleted = (
        base.filter(UrlAnalysisHistory.id.in_(ids)).delete(synchronize_session=False)
    )
    db.commit()
    return {"ok": True, "deleted": int(deleted or 0), "requested_ids": ids}


def _rank_comments_for_analysis(comments: list[dict], max_n: int) -> list[dict]:
    """
    Build a representative subset for analysis:
    - keep high-engagement comments
    - keep balance across sentiment buckets when possible
    This reduces bias from only top-liked comments.
    """
    if not comments:
        return []
    n = max(1, max_n)
    if len(comments) <= n:
        return comments

    neg = [c for c in comments if c.get("sentiment") == "negative"]
    pos = [c for c in comments if c.get("sentiment") == "positive"]
    neu = [c for c in comments if c.get("sentiment") == "neutral"]
    other = [c for c in comments if c.get("sentiment") not in {"negative", "positive", "neutral"}]

    for pool in (neg, pos, neu, other):
        pool.sort(
            key=lambda c: (
                float(c.get("like_count") or 0),
                float(c.get("reply_count") or 0),
                float(c.get("sentiment_score") or 0),
            ),
            reverse=True,
        )

    selected: list[dict] = []
    seen: set[tuple[str | None, str | None]] = set()

    def _add(c: dict) -> None:
        key = ((c.get("comment_text") or "").strip(), (c.get("username") or "").strip().lower())
        if key in seen:
            return
        seen.add(key)
        selected.append(c)

    total = len(comments)
    quotas = {
        "negative": max(1, round(n * (len(neg) / total))) if neg else 0,
        "positive": max(1, round(n * (len(pos) / total))) if pos else 0,
        "neutral": max(1, round(n * (len(neu) / total))) if neu else 0,
    }

    while sum(quotas.values()) > n:
        for k in ("neutral", "positive", "negative"):
            if quotas.get(k, 0) > 1 and sum(quotas.values()) > n:
                quotas[k] -= 1
    while sum(quotas.values()) < n:
        if len(neg) >= len(pos) and len(neg) >= len(neu) and neg:
            quotas["negative"] = quotas.get("negative", 0) + 1
        elif len(pos) >= len(neu) and pos:
            quotas["positive"] = quotas.get("positive", 0) + 1
        elif neu:
            quotas["neutral"] = quotas.get("neutral", 0) + 1
        else:
            break
        if sum(quotas.values()) >= n:
            break

    for bucket, pool in (("negative", neg), ("positive", pos), ("neutral", neu)):
        take = min(len(pool), quotas.get(bucket, 0))
        for c in pool[:take]:
            _add(c)

    if len(selected) < n:
        global_ranked = sorted(
            comments,
            key=lambda c: (
                float(c.get("like_count") or 0),
                float(c.get("reply_count") or 0),
                float(c.get("sentiment_score") or 0),
            ),
            reverse=True,
        )
        for c in global_ranked:
            _add(c)
            if len(selected) >= n:
                break

    return selected[:n]


def _generate_trend_and_recommendation(
    title: str,
    content_preview: str,
    all_comments: list[dict],
    summary_stats: dict,
) -> tuple[str | None, str | None]:
    """Use Gemini to generate a trend summary and recommendation based on ALL comments."""
    if not resolve_gemini_api_key():
        return _fallback_trend(all_comments, summary_stats), _fallback_recommendation(summary_stats)

    sample_comments = []
    neg_comments = [c for c in all_comments if c.get("sentiment") == "negative"]
    pos_comments = [c for c in all_comments if c.get("sentiment") == "positive"]
    neu_comments = [c for c in all_comments if c.get("sentiment") == "neutral"]
    for pool in [neg_comments, pos_comments, neu_comments]:
        for c in pool[:10]:
            txt = (c.get("comment_text") or c.get("text") or "")[:120]
            sample_comments.append(f"  [{c.get('sentiment', '?')}] {txt}")

    comment_block = "\n".join(sample_comments[:30])
    stats = summary_stats

    prompt = (
        "Bạn là chuyên gia phân tích truyền thông và dư luận mạng xã hội. "
        "Dựa trên dữ liệu bình luận bên dưới, hãy viết 2 phần bằng tiếng Việt:\n\n"
        "## PHẦN 1 — XU HƯỚNG DƯ LUẬN (4-6 câu, đoạn văn liền)\n"
        "Phân tích ý nghĩa: người đọc đang tranh luận chủ đề gì, có mấy nhóm quan điểm, "
        "điểm nóng (lo ngại, kỳ vọng, so sánh). "
        "KHÔNG nhắc lại dạng \"có X% tích cực, Y% tiêu cực\" hoặc \"qua phân tích N bình luận\" — "
        "số liệu đã có ở biểu đồ; hãy giải thích vì sao dư luận có xu hướng đó.\n\n"
        "## PHẦN 2 — KHUYẾN NGHỊ (2-4 gạch đầu dòng)\n"
        "Dựa trên phân tích, đưa ra lời khuyên cho người quản lý truyền thông/thương hiệu: "
        "nên phản hồi thế nào, cần chú ý điều gì, hành động cụ thể.\n\n"
        f"--- DỮ LIỆU ---\n"
        f"Tiêu đề bài viết: {title}\n"
        f"Nội dung tóm tắt: {content_preview[:300]}\n"
        f"Tổng bình luận phân tích: {stats['total']}\n"
        f"Tích cực: {stats['positive']} ({stats['positive_ratio']}%), "
        f"Trung lập: {stats['neutral']} ({stats['neutral_ratio']}%), "
        f"Tiêu cực: {stats['negative']} ({stats['negative_ratio']}%)\n\n"
        f"Mẫu bình luận tiêu biểu:\n{comment_block}\n"
    )

    text = (gemini_generate_simple(prompt) or "").strip()
    if not text:
        return _fallback_trend(all_comments, summary_stats), _fallback_recommendation(summary_stats)

    trend = None
    recommendation = None
    if "## PHẦN 2" in text:
        parts = text.split("## PHẦN 2")
        trend = parts[0].replace("## PHẦN 1", "").replace("— XU HƯỚNG DƯ LUẬN", "").strip().strip("-—").strip()
        recommendation = parts[1].replace("— KHUYẾN NGHỊ", "").strip().strip("-—").strip()
    elif "PHẦN 2" in text:
        parts = text.split("PHẦN 2")
        trend = parts[0].replace("PHẦN 1", "").replace("XU HƯỚNG", "").strip().strip("-—:").strip()
        recommendation = parts[1].replace("KHUYẾN NGHỊ", "").strip().strip("-—:").strip()
    else:
        trend = text

    return trend or _fallback_trend(all_comments, summary_stats), recommendation or _fallback_recommendation(summary_stats)


def _fallback_trend(comments: list[dict], stats: dict) -> str:
    total = stats["total"]
    if total == 0:
        return "Chưa có dữ liệu bình luận để phân tích xu hướng."

    dominant = "trung lập"
    if stats["positive"] > stats["negative"] and stats["positive"] > stats["neutral"]:
        dominant = "tích cực"
    elif stats["negative"] > stats["positive"]:
        dominant = "tiêu cực"

    return (
        f"Dư luận đang nghiêng về sắc thái {dominant} — xem biểu đồ để biết tỷ lệ. "
        "Nên đọc các bình luận tiêu biểu bên dưới để nắm lý do cụ thể."
    )


def _fallback_recommendation(stats: dict) -> str:
    neg_ratio = stats.get("negative_ratio", 0)
    if neg_ratio >= 40:
        return (
            "• Tỷ lệ tiêu cực CAO — cần phản hồi chính thức trong 2-4 giờ.\n"
            "• Xác định nhóm vấn đề được phản ánh nhiều nhất để ưu tiên xử lý.\n"
            "• Chuẩn bị Q&A và thông điệp nhất quán cho đội CSKH."
        )
    if neg_ratio >= 20:
        return (
            "• Có tín hiệu tiêu cực đáng lưu ý — theo dõi sát diễn biến.\n"
            "• Chuẩn bị phương án trả lời nếu xu hướng tiêu cực tăng.\n"
            "• Tận dụng ý kiến tích cực để cân bằng dư luận."
        )
    return (
        "• Tình hình tổng thể ổn định — tiếp tục theo dõi.\n"
        "• Tận dụng feedback tích cực cho nội dung truyền thông.\n"
        "• Ghi nhận các ý kiến đóng góp để cải thiện sản phẩm/dịch vụ."
    )


def _compute_risk(sentiment: str, sentiment_score: float, comment_stats: dict | None) -> tuple[str, float]:
    """Compute a risk level and 0-100 score from content + comment sentiment."""
    base_score = 0.0
    if sentiment == "negative":
        base_score = 40 + (sentiment_score * 30)
    elif sentiment == "neutral":
        base_score = 15
    else:
        base_score = 5

    if comment_stats and comment_stats.get("total", 0) > 0:
        comment_total = int(comment_stats.get("total", 0) or 0)
        neg_ratio = comment_stats.get("negative_ratio", 0)
        comment_signal = neg_ratio * 0.9
        if neg_ratio >= 50:
            comment_signal = max(comment_signal, 75)
        # Low sample -> lower confidence, avoid overreacting.
        confidence = min(1.0, comment_total / 25.0)
        blended = (base_score * (1.0 - confidence)) + (comment_signal * confidence)
        base_score = max(base_score, blended)

    score = min(round(base_score, 1), 100)
    if score >= 70:
        level = "CRITICAL"
    elif score >= 45:
        level = "HIGH"
    elif score >= 25:
        level = "MEDIUM"
    else:
        level = "LOW"
    return level, score


def _generate_content_recommendation(
    title: str,
    sentiment: str,
    sentiment_score: float,
    negative_sentences: list[str],
    risk_level: str,
) -> tuple[str, str]:
    """Fallback trend + recommendation when no comments are available."""
    if resolve_gemini_api_key():
        neg_block = "\n".join(f"  - {s[:120]}" for s in negative_sentences[:5])
        prompt = (
            "Bạn là chuyên gia phân tích truyền thông. Dựa trên bài viết sau, viết 2 phần bằng tiếng Việt:\n\n"
            "## PHẦN 1 — ĐÁNH GIÁ TỔNG QUAN (2-3 câu)\n"
            "Nhận xét ngắn gọn về tone giọng, nội dung chính, rủi ro truyền thông.\n\n"
            "## PHẦN 2 — KHUYẾN NGHỊ (2-3 gạch đầu dòng)\n"
            "Lời khuyên cụ thể cho người quản lý truyền thông.\n\n"
            f"--- DỮ LIỆU ---\n"
            f"Tiêu đề: {title}\n"
            f"Sentiment: {sentiment} (score {sentiment_score:.2f})\n"
            f"Mức rủi ro: {risk_level}\n"
            f"Câu tiêu cực:\n{neg_block or '(không có)'}\n"
        )
        text = (gemini_generate_simple(prompt) or "").strip()
        if text:
            if "## PHẦN 2" in text:
                parts = text.split("## PHẦN 2")
                trend = parts[0].replace("## PHẦN 1", "").replace("— ĐÁNH GIÁ TỔNG QUAN", "").strip().strip("-—").strip()
                rec = parts[1].replace("— KHUYẾN NGHỊ", "").strip().strip("-—").strip()
                return trend, rec
            return text, ""

    if sentiment == "negative":
        trend = (
            f"Bài viết \"{title[:60]}\" có tone giọng tiêu cực rõ rệt. "
            f"Nội dung chứa {len(negative_sentences)} câu tiêu cực đáng chú ý."
        )
        rec = (
            "• Cần theo dõi sát phản ứng dư luận với bài viết này.\n"
            "• Chuẩn bị phương án phản hồi nếu nội dung lan truyền rộng.\n"
            "• Xem xét liên hệ tòa soạn/tác giả nếu thông tin sai lệch."
        )
    elif sentiment == "neutral":
        trend = f"Bài viết \"{title[:60]}\" có nội dung trung lập, không có rủi ro truyền thông đáng kể."
        rec = (
            "• Tiếp tục theo dõi bài viết để phát hiện phản ứng muộn.\n"
            "• Tận dụng nội dung này cho hoạt động PR nếu phù hợp."
        )
    else:
        trend = f"Bài viết \"{title[:60]}\" có tone giọng tích cực, tốt cho hình ảnh thương hiệu."
        rec = (
            "• Nội dung tích cực — có thể chia sẻ lại trên các kênh truyền thông.\n"
            "• Tận dụng bài viết cho các hoạt động marketing."
        )
    return trend, rec


def _extract_fb_post_section(markdown: str, page_title: str = "") -> str:
    """
    Extract only the target Facebook post content + comments from full page markdown.
    Crawl4AI returns the entire Facebook page (nav, sidebar, stories, ads, contacts).
    This strips noise and returns just the post body + comment text.
    """
    import re as _re
    lines = markdown.split('\n')

    # --- Markers that indicate navigation/header/sidebar (before the post) ---
    _NAV_MARKERS = [
        'menu trên facebook', '### lối tắt', '### tạo bài viết',
        'quyền riêng tư', 'điều khoản', '### tin', '### stories',
        '### bài viết trên bảng feed', '### news feed posts',
        'create a post', 'tạo bài viết mới', '### home',
        '### marketplace', '### watch', '### gaming',
    ]

    # --- Markers that indicate end of post content (after comments) ---
    _END_MARKERS = [
        '### người liên hệ', '### nhóm chat', '### contacts',
        '### group conversations', 'đang hoạt động',
        '### được tài trợ', '### sponsored',
        '### gợi ý cho bạn', '### suggested for you',
        '### bài viết liên quan', '### related posts',
        '### people you may know', '### những người bạn có thể biết',
        '### pages you may like', '### trang bạn có thể thích',
        '### more stories', '### xem thêm bài viết',
        'google ads', 'google.com', 'quảng cáo google',
    ]

    # --- Phase 1: Find where nav/header ends ---
    content_start = 0
    for i, line in enumerate(lines):
        low = line.strip().lower()
        if any(m in low for m in _NAV_MARKERS):
            content_start = i + 1

    # --- Phase 2: Find where post+comments end (sidebar/ads/other posts start) ---
    content_end = len(lines)
    search_start = content_start + 5
    for i in range(search_start, len(lines)):
        low = lines[i].strip().lower()
        if any(m in low for m in _END_MARKERS):
            content_end = i
            break

    # --- Phase 3: Within the content region, try to isolate only ONE post ---
    # Facebook post detail pages typically show one post then "related" content
    # Look for patterns that indicate "another post" or "ad" starting
    _ANOTHER_POST_SIGNALS = [
        'được tài trợ', 'sponsored',
        'gợi ý cho bạn', 'suggested for you',
        'bài viết liên quan', 'related posts',
    ]

    final_end = content_end
    comment_indices = [i for i in range(content_start, content_end)
                       if 'comment_id=' in lines[i]]
    last_comment = comment_indices[-1] if comment_indices else content_start + 20

    for i in range(last_comment + 1, content_end):
        low = lines[i].strip().lower()
        if any(sig in low for sig in _ANOTHER_POST_SIGNALS):
            final_end = i
            break

    content_end = final_end

    comment_start_re = _re.compile(
        r"^\*+\s*\d+\s*(phút|giờ|ngày|tuần|tháng|năm|m|h|d|w)\b",
        _re.I,
    )

    # --- Phase 4: Clean the extracted lines ---
    clean_lines = []
    started_comment_zone = False
    for line in lines[content_start:content_end]:
        stripped = line.strip()
        if not stripped:
            clean_lines.append(line)
            continue
        low = stripped.lower()
        if any(k in low for k in ("phù hợp nhất", "most relevant", "tất cả bình luận", "all comments", "mới nhất", "newest")):
            started_comment_zone = True
            continue
        if _re.search(r"\bxem\s+(tất cả\s*)?\d+\s+phản hồi\b", low) or "xem thêm bình luận" in low:
            started_comment_zone = True
            continue
        if comment_start_re.match(stripped):
            started_comment_zone = True
            continue
        if started_comment_zone:
            # Không kéo comment lẫn vào content preview.
            continue
        if stripped.startswith('![](data:image/svg') or stripped.startswith('![](data:image/png'):
            continue
        if len(stripped) > 400 and 'data:image' in stripped:
            continue
        if any(term in low for term in _FB_TECHNICAL_NOISE_TERMS):
            continue
        if stripped.count("%3C") + stripped.count("%20") + stripped.count("\\u") >= 5:
            continue
        if _re.match(r'^\[?\s*\]?\(https://(www\.|web\.)?facebook\.com/?\)$', stripped):
            continue
        clean_lines.append(line)

    result = '\n'.join(clean_lines).strip()
    return result if _is_usable_fb_main_content(clean_facebook_article_text(result)) else ""


def _crawl_news_comments(url: str, limit: int = 50) -> list[dict]:
    lower = (url or "").lower()
    if "tuoitre.vn" in lower:
        return crawl_tuoitre_comments(url, limit=limit)
    if "vnexpress.net" in lower:
        return crawl_vnexpress_comments(url, limit=limit)
    if "dantri.com.vn" in lower:
        return crawl_dantri_comments(url, limit=limit)
    if "thanhnien.vn" in lower:
        return crawl_thanhnien_comments(url, limit=limit)
    return []


def _news_has_dedicated_comment_api(url: str) -> bool:
    """
    Các báo đã có nhánh API trong _crawl_news_comments.
    Nếu API trả 0 bình luận thì đó là trạng thái thật — không parse markdown page
    (tránh hiển thị nhầm label form, tốc độ video, link… như bình luận).
    """
    low = (url or "").lower()
    return any(
        h in low
        for h in ("tuoitre.vn", "vnexpress.net", "dantri.com.vn", "thanhnien.vn")
    )


@router.post("", response_model=UrlAnalyzeResult)
async def analyze_url(
    payload: UrlAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    url = (payload.url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL không hợp lệ")
    original_url = url

    mc = min(300, max(1, int(payload.max_comments)))

    low_url = url.lower()
    if "/share/" in low_url and ("facebook.com" in low_url or "fb.com" in low_url):
        url = expand_facebook_share_url(url)
        if url == original_url:
            logger.info("FB share URL could not be resolved to canonical: %s", original_url)

    source_type = _detect_source_type(url, payload.platform)
    fb_parse_limit = (
        min(120, max(28, mc * 4))
        if source_type == "facebook"
        else min(350, max(80, mc * 10))
    )

    # ── YouTube ──
    if source_type == "youtube":
        from backend.services.youtube_service import (
            extract_video_id, get_video_details, get_video_comments, is_youtube_configured
        )
        vid = extract_video_id(url)
        if vid and is_youtube_configured():
            details = get_video_details(vid)
            if details:
                title = details.get("title", "YouTube Video")
                content_text = f"{title}. {details.get('description', '')}"
                yt_fetch = max(100, min(500, int(mc)))
                yt_comments = get_video_comments(vid, max_results=yt_fetch, order="relevance")

                sentiment_data = await analyze_sentiment_async(content_text[:512])
                emotion_data = ml_service.detect_emotion(content_text[:512])
                yt_neg_sentences = extract_negative_sentences(content_text)
                comment_stats = _build_comment_summary(yt_comments) if yt_comments else None

                yt_sentiment = sentiment_data.get("label", "neutral")
                yt_score = sentiment_data.get("score", 0.5)
                yt_risk_level, yt_risk_score = _compute_risk(yt_sentiment, yt_score, comment_stats)

                trend, rec = (None, None)
                if yt_comments and comment_stats and comment_stats["total"] > 0:
                    trend, rec = _generate_trend_and_recommendation(title, content_text[:300], yt_comments, comment_stats)
                else:
                    trend, rec = _generate_content_recommendation(title, yt_sentiment, yt_score, yt_neg_sentences[:5], yt_risk_level)

                metrics = _extract_metrics_from_payload("youtube", details, len(yt_comments or []))
                media = [{"type": "image", "url": details.get("thumbnail_url")}] if details.get("thumbnail_url") else []
                quality = _data_quality_status("success", content_text, yt_comments or [], media, "youtube")
                risk_detail = score_content_risk(
                    sentiment=yt_sentiment,
                    negative_ratio=(comment_stats or {}).get("negative_ratio", 0) / 100,
                    comment_count=(comment_stats or {}).get("total", 0),
                    reaction_count=int(details.get("like_count") or 0),
                    text=content_text,
                )
                ai_analysis = _build_ai_analysis(
                    title=title,
                    content_text=content_text,
                    comments=yt_comments or [],
                    comments_summary=comment_stats,
                    sentiment=yt_sentiment,
                    sentiment_score=yt_score,
                    emotion=emotion_data.get("label"),
                    risk_level=yt_risk_level,
                    risk_score=yt_risk_score,
                    risk_reasons=risk_detail.get("reasons", []),
                    ai_summary=generate_ai_summary(title, content_text) or summarize_article_content(title, content_text),
                    recommendation=rec,
                    source_type="youtube",
                )
                yt_nc = [_normalize_url_comment_row(c, i) for i, c in enumerate((yt_comments or [])[:mc])]
                result = UrlAnalyzeResult(
                    success=True,
                    crawl_status="success",
                    url=url,
                    title=title,
                    content_preview=content_text[:500],
                    ai_summary=ai_analysis["summary"],
                    sentiment=yt_sentiment,
                    sentiment_score=yt_score,
                    emotion=emotion_data.get("label"),
                    keywords=extract_keywords(content_text),
                    negative_sentences=yt_neg_sentences[:5],
                    source_type="youtube",
                    youtube_meta=details,
                    comments=yt_nc if yt_nc else None,
                    comments_sentiment_summary=comment_stats,
                    ai_trend_summary=trend,
                    ai_recommendation=rec,
                    risk_level=yt_risk_level,
                    risk_score=yt_risk_score,
                    notable_comments=None,
                    negative_alert=None,
                    comment_insights=None,
                    source_info={
                        "url": url,
                        "platform": "youtube",
                        "platform_type": "youtube",
                        "source_type": "youtube",
                        "source_name": details.get("channel") or "YouTube",
                        "author": details.get("channel"),
                        "published_at": details.get("published_at"),
                        "crawled_at": datetime.utcnow().isoformat(),
                        "crawl_status": "success",
                        "data_quality": quality.get("status") if isinstance(quality, dict) else None,
                        "failure_reason": None,
                    },
                    content={
                        "title": title,
                        "main_text": content_text[: min(len(content_text), 6000)],
                        "preview": content_text[:500],
                        "original_url": url,
                    },
                    article={
                        "title": title,
                        "main_content": content_text[: min(len(content_text), 6000)],
                        "excerpt": None,
                        "published_at": details.get("published_at"),
                        "original_url": url,
                        "final_url": url,
                        "metrics": metrics,
                    },
                    comments_meta={
                        "parsed_total": len(yt_comments or []),
                        "returned": min(len(yt_comments or []), mc),
                        "limit": mc,
                        "truncated": len(yt_comments or []) > mc,
                    },
                    media=media,
                    metrics=metrics,
                    ai_analysis=ai_analysis,
                    data_quality=quality,
                )
                result.history_id = _persist_url_history(current_user.id, result)
                return result

    # ── Crawl content via Crawl4AI (giống Reputa-Demo1: Crawl4AI trước, parser markdown Demo1) ──
    # Cookie + mbasic chỉ dùng khi markdown không trích được bình luận.
    is_facebook = source_type == "facebook"
    has_fb_cookie = bool(settings.FACEBOOK_COOKIE.strip())
    wall_no_comments = False
    crawl_timeout = 120 if is_facebook else (200 if source_type in {"instagram", "tiktok"} else 60)
    data: dict | None = None
    mob_data: dict | None = None  # mbasic / cookie — gộp BL với Crawl4AI
    social_bundle: dict | None = None

    crawl_kw: dict = {}
    ua_scroll = int(getattr(settings, "URL_ANALYZER_FB_MAX_SCROLL_STEPS", 0) or 0)
    if is_facebook and ua_scroll > 0:
        crawl_kw["facebook_scroll_steps"] = ua_scroll

    if is_facebook and not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        try:
            mob_try = crawl_facebook_mobile(url, timeout=55)
            md0 = (mob_try.get("markdown") or "").strip()
            if not mob_try.get("is_login_wall") and len(md0) > 80:
                data = {
                    "title": mob_try.get("title") or "",
                    "markdown": md0,
                    "raw_html": mob_try.get("raw_html") or "",
                    "is_login_wall": False,
                }
                mob_data = mob_try
        except Exception as exc:
            logger.info("FB mbasic-only (browser crawl tắt): %s", exc)
        if not data or not (data.get("markdown") or "").strip():
            raise HTTPException(
                status_code=400,
                detail=(
                    "Facebook browser crawl đã tắt (REPUTA_FACEBOOK_BROWSER_CRAWL=false). "
                    "Không lấy đủ nội dung qua mbasic — thêm FACEBOOK_COOKIE hoặc Graph API, "
                    "hoặc bật REPUTA_FACEBOOK_BROWSER_CRAWL=true nếu chấp nhận Chromium."
                ),
            )
    else:
        try:
            data = crawl4ai_url(
                url,
                timeout=crawl_timeout,
                facebook_force_enhanced=is_facebook,
                **crawl_kw,
            )
        except Crawl4aiError as exc:
            if is_facebook:
                raise HTTPException(
                    status_code=400,
                    detail=f"Không thể crawl Facebook: {exc}",
                ) from exc
            raise HTTPException(status_code=400, detail=f"Không thể crawl URL: {exc}") from exc

    full_markdown = (data.get("markdown") or "").strip()
    # Facebook: Crawl4AI đôi khi trả rỗng (share URL / tường đăng nhập) — thử mbasic
    if not full_markdown and is_facebook and getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
        try:
            mob_try = crawl_facebook_mobile(url, timeout=55)
            md_fb = (mob_try.get("markdown") or "").strip()
            if not mob_try.get("is_login_wall") and len(md_fb) > 80:
                data = {
                    **(data or {}),
                    "markdown": md_fb,
                    "title": mob_try.get("title") or data.get("title") if data else "",
                    "raw_html": mob_try.get("raw_html") or "",
                    "is_login_wall": False,
                }
                full_markdown = md_fb
                mob_data = mob_try
        except Exception as exc:
            logger.info("FB fallback mbasic (markdown rỗng từ Crawl4AI): %s", exc)

    if not full_markdown:
        raise HTTPException(status_code=400, detail="Không tìm thấy nội dung từ URL.")

    raw_html = (data.get("raw_html", "") or "")
    fb_login_wall = bool(data.get("is_login_wall", False))
    fb_links = data.get("fb_post_links") if isinstance(data.get("fb_post_links"), list) else None
    fb_page_type = _facebook_page_type(raw_html, full_markdown, url) if is_facebook else None
    fb_preview_title = _extract_fb_preview_title(raw_html, data.get("title") or "") if is_facebook else ""
    fb_og_excerpt = _extract_fb_og_description(raw_html) if is_facebook else ""
    fb_html_engagement = _extract_fb_engagement_from_html(raw_html) if is_facebook else {}
    fb_content_reasons: list[str] = []
    fb_has_main_content = True

    all_comments: list[dict] = []
    analyzed_comments: list[dict] = []
    comments_summary = None
    facebook_meta = None
    trend_summary = None
    recommendation = None

    if is_facebook:
        logger.info("FB: markdown len=%s parse_limit=%s", len(full_markdown), fb_parse_limit)
        from_c4 = crawl_facebook_comments(full_markdown, url, limit=fb_parse_limit)
        from_html_c4 = []
        # HTML từ Crawl4AI (mbasic pattern) — luôn thử nếu markdown parser ít bình luận
        if raw_html and not fb_login_wall and (not from_c4 or len(from_c4) < 8):
            from_html_c4 = crawl_facebook_comments_from_html(raw_html, url, limit=fb_parse_limit)
        mob_extra: list[dict] = []
        # Gộp mbasic/m (Demo1): luôn gọi để lấy BL khi có cookie hoặc bài public
        if not mob_data:
            try:
                mob_data = crawl_facebook_mobile(url, timeout=55)
                fb_login_wall = fb_login_wall or bool(mob_data.get("is_login_wall"))
                if not mob_data.get("is_login_wall"):
                    mh = mob_data.get("raw_html") or ""
                    if mh:
                        mob_extra.extend(
                            crawl_facebook_comments_from_html(mh, url, limit=fb_parse_limit)
                        )
                    mob_extra.extend(
                        crawl_facebook_comments(
                            mob_data.get("markdown") or "", url, limit=fb_parse_limit
                        )
                    )
                raw_html = raw_html or (mob_data.get("raw_html") or "")
            except Exception as exc:
                logger.info("FB mobile (merge): %s", exc)
        pools = [from_c4]
        if from_html_c4:
            pools.append(from_html_c4)
        if mob_extra:
            pools.append(mob_extra)
        all_comments = merge_facebook_comment_lists(*pools)

        all_comments = [
            c for c in all_comments
            if not is_fb_login_placeholder_text((c.get("comment_text") or "").strip())
            and _is_usable_fb_comment_text((c.get("comment_text") or "").strip())
        ]
        raw_fb_parsed = len(all_comments)
        analyzed_comments = _rank_comments_for_analysis(all_comments, mc)

        if mob_data and not mob_data.get("is_login_wall") and _is_fb_login_wall_content(full_markdown):
            body_markdown = _extract_fb_post_section(
                _narrow_fb_markdown_by_canonical(
                    mob_data.get("markdown") or full_markdown, url, fb_links,
                ),
                page_title=(mob_data.get("title") or data.get("title") or ""),
            )
        else:
            body_markdown = _extract_fb_post_section(
                _narrow_fb_markdown_by_canonical(full_markdown, url, fb_links),
                page_title=(data.get("title") or ""),
            )
        content_text = clean_facebook_article_text(body_markdown)
        title = (
            fb_preview_title
            or (data.get("title") or (mob_data.get("title") if mob_data else "") or "").strip()
            or url
        )
        fb_content_reasons = _fb_text_noise_reasons(content_text)
        fb_has_main_content = _is_usable_fb_main_content(content_text)
        if not fb_has_main_content:
            logger.info(
                "FB main content rejected: url=%s page_type=%s reasons=%s preview_title=%s markdown_len=%s html_len=%s",
                url,
                fb_page_type,
                fb_content_reasons,
                fb_preview_title[:160],
                len(full_markdown),
                len(raw_html),
            )
            content_text = ""
        # Có link comment_id trong crawl nhưng parser ra 0 BL → không báo "bắt đăng nhập" (lỗi parser/khác cấu trúc)
        crawl_blob = f"{full_markdown}\n{raw_html or ''}"
        has_comment_markers = "comment_id=" in crawl_blob or 'data-sigil="comment' in crawl_blob.lower()
        wall_no_comments = (
            raw_fb_parsed == 0
            and (fb_login_wall or _is_fb_login_wall_content(full_markdown))
            and not has_comment_markers
        )
        fb_auth_issue = (
            ("login_required" if has_fb_cookie else "needs_cookie") if wall_no_comments else None
        )
        facebook_meta = {
            "page_name": title if title != url else "Facebook Page",
            "comments_extracted": len(all_comments),
            "comments_matched_in_crawl": raw_fb_parsed,
            "analysis_cap": mc,
            "login_wall": wall_no_comments,
            "cookie_configured": has_fb_cookie,
            "auth_issue": fb_auth_issue,
            "crawl_note": (
                "Facebook lazy-load bình luận — nếu số lệch so với giao diện, tăng FACEBOOK_CRAWL_MAX_SCROLL_STEPS trong backend/.env (ví dụ 120)."
                if raw_fb_parsed > 0
                else (
                    "Đã thấy dấu vết bình luận trong trang nhưng parser chưa tách được — thử cập nhật FACEBOOK_COOKIE hoặc dùng URL bài viết trực tiếp."
                    if raw_fb_parsed == 0 and has_comment_markers
                    else None
                )
            ),
            "auth_hint_vn": (
                "Facebook trả về trang đăng nhập hoặc chặn nội dung — không lấy được bình luận. "
                "Thêm FACEBOOK_COOKIE (sao chép từ DevTools → Application → Cookies) "
                "hoặc FACEBOOK_STORAGE_STATE (Playwright) trong backend/.env."
                if wall_no_comments
                else None
            ),
            "page_type": fb_page_type,
            "preview_title": fb_preview_title or None,
            "main_content_rejected_reasons": fb_content_reasons if not fb_has_main_content else [],
        }
    else:
        body_markdown = full_markdown
        if source_type in {"tiktok", "instagram"}:
            social_bundle = normalize_url_social_bundle(
                source_type,
                url,
                full_markdown,
                raw_html,
                max_chars=min(8000, int(payload.max_chars or 6000)),
                comment_limit=min(320, fb_parse_limit),
            )
            content_text = (social_bundle.get("main_text") or "").strip()
            title = (
                (social_bundle.get("title_hint") or "").strip()
                or (data.get("title") or "").strip()
                or url
            )
        else:
            content_text = clean_article_text(full_markdown) or ""
            title = (data.get("title") or "").strip() or url
            if not is_facebook and source_type not in {"youtube", "tiktok", "instagram"}:
                title = _resolve_news_style_title(
                    page_title=title, url=url, raw_html=raw_html, full_markdown=full_markdown
                )
        if not content_text:
            from backend.utils.text_processing import markdown_to_text
            content_text = markdown_to_text(full_markdown).strip()

    if payload.max_chars:
        content_text = content_text[:payload.max_chars]

    if not content_text:
        if not (is_facebook and (fb_preview_title or title)):
            raise HTTPException(status_code=404, detail="Nội dung sau khi làm sạch rỗng.")

    insufficient_main_content = bool(is_facebook and not fb_has_main_content)
    analysis_text = content_text if content_text else (fb_preview_title or title or "")
    if insufficient_main_content:
        sentiment_data = {"label": "neutral", "score": 0.5}
        emotion_data = {"label": "neutral"}
        keywords = extract_keywords(fb_preview_title or title, limit=10)
        negative_sentences = []
        ai_summary = None
    else:
        sentiment_data = await analyze_sentiment_async(analysis_text[:512])
        emotion_data = ml_service.detect_emotion(analysis_text[:512])
        keywords = extract_keywords(analysis_text, limit=10)
        negative_sentences = extract_negative_sentences(analysis_text)
        ai_summary = generate_ai_summary(title, content_text) or summarize_article_content(title, content_text)

    if source_type == "news":
        all_comments = _crawl_news_comments(url, limit=mc)
        logger.info(f"News API: found {len(all_comments)} comments")
        if not all_comments and not _news_has_dedicated_comment_api(url):
            all_comments = extract_comments_from_content(full_markdown, url, limit=mc, is_facebook=False)
    elif source_type in {"tiktok", "instagram"}:
        base_sc = (social_bundle or {}).get("comments") or []
        extra_sc = extract_social_comments_from_markdown(full_markdown, source_type, limit=min(400, fb_parse_limit))
        all_comments = merge_url_social_comments(base_sc, extra_sc)
        for c in all_comments:
            c["article_url"] = url
    elif source_type != "facebook":
        all_comments = extract_comments_from_content(full_markdown, url, limit=mc, is_facebook=False)

    if all_comments:
        comments_summary = _build_comment_summary(all_comments)
        if not analyzed_comments:
            analyzed_comments = _rank_comments_for_analysis(all_comments, mc)

    # ── Risk assessment ──
    content_sentiment = sentiment_data.get("label", "neutral")
    content_score = sentiment_data.get("score", 0.5)
    risk_level, risk_score = _compute_risk(content_sentiment, content_score, comments_summary)

    # ── Trend summary + recommendation (ALWAYS generated) ──
    if insufficient_main_content:
        trend_summary = "Chưa phân tích xu hướng nội dung vì chưa lấy được phần thân bài Facebook."
        recommendation = (
            "• Không kết luận từ dữ liệu hiện tại.\n"
            "• Thử link canonical hoặc cập nhật session/cookie Facebook.\n"
            "• Kiểm tra bài viết có public không rồi crawl lại."
        )
    elif all_comments and comments_summary and comments_summary["total"] > 0:
        trend_summary, recommendation = _generate_trend_and_recommendation(
            title, content_text[:300], analyzed_comments or all_comments, comments_summary
        )
    else:
        trend_summary, recommendation = _generate_content_recommendation(
            title, content_sentiment, content_score, negative_sentences[:5], risk_level
        )

    # ── Tiêu biểu: tương tác + tiêu cực + tích cực (tránh trùng) ──
    notable: list[dict] = []
    seen_n: set[tuple[str | None, str | None]] = set()

    def _add_notable(c: dict, reason: str) -> None:
        k = (c.get("comment_text"), c.get("username"))
        if k in seen_n:
            return
        seen_n.add(k)
        notable.append({**c, "notable_reason": reason})

    if all_comments:
        for c in sorted(
            all_comments,
            key=lambda x: float(x.get("like_count") or 0),
            reverse=True,
        )[:5]:
            _add_notable(c, "Tương tác cao (ước lượng từ crawl)")
        neg_sorted = sorted(
            [c for c in all_comments if c.get("sentiment") == "negative"],
            key=lambda c: c.get("sentiment_score", 0.5),
            reverse=True,
        )
        pos_sorted = sorted(
            [c for c in all_comments if c.get("sentiment") == "positive"],
            key=lambda c: c.get("sentiment_score", 0.5),
            reverse=True,
        )
        for c in neg_sorted[:5]:
            _add_notable(c, "Tiêu cực nhất")
        for c in pos_sorted[:3]:
            _add_notable(c, "Tích cực nhất")

    negative_alert: str | None = None
    if comments_summary and comments_summary.get("total", 0) > 0:
        nr = float(comments_summary.get("negative_ratio") or 0)
        if nr >= 30.0 or risk_level in ("HIGH", "CRITICAL"):
            negative_alert = (
                f"Cảnh báo dư luận: khoảng {nr:.0f}% bình luận mang sắc thái tiêu cực; "
                f"mức rủi ro {risk_level} ({risk_score:.0f}/100). Nên theo dõi và chuẩn bị phản hồi phù hợp."
            )

    comment_insights: dict[str, Any] | None = None
    if is_facebook and facebook_meta is not None:
        comment_insights = {
            "ranking_note": (
                "Mẫu bình luận dùng để hiển thị/phân tích được chọn theo hướng đại diện hơn "
                "(cân bằng sentiment + ưu tiên tương tác), giúp đánh giá khách quan hơn so với chỉ lấy top like."
            ),
            "matched_in_crawl": facebook_meta.get("comments_matched_in_crawl"),
            "analysis_cap": mc,
        }

    parsed_comment_total = len(all_comments or [])
    extra_imgs = data.get("image_urls") if isinstance(data.get("image_urls"), list) else None
    if social_bundle and isinstance(social_bundle.get("image_urls"), list):
        merged_imgs = list(dict.fromkeys([*(extra_imgs or []), *social_bundle["image_urls"]]))
        extra_imgs = merged_imgs or extra_imgs
    article_flow: list[dict[str, Any]] = []
    if source_type in {"news", "web"} and (raw_html or "").strip():
        try:
            article_flow = extract_article_flow_from_html(raw_html, url)
        except Exception as e:
            logger.warning("extract_article_flow_from_html failed: %s", e)
            article_flow = []

    media = extract_url_media(
        source_type,
        full_markdown,
        raw_html,
        extra_image_urls=extra_imgs,
        max_items=12,
        reading_order=source_type in {"news", "web"},
        page_url=url,
    )
    if source_type in {"news", "web"} and article_flow:
        flow_media = [b for b in article_flow if b.get("url") and b.get("type") in {"image", "video"}]
        if flow_media:
            media = []
            for b in flow_media:
                if len(media) >= 12:
                    break
                if b.get("type") == "image":
                    media.append(
                        {
                            "type": "image",
                            "url": b["url"],
                            "caption": b.get("caption"),
                            "source": "article_flow",
                            "confidence": "high",
                        }
                    )
                elif b.get("type") == "video":
                    media.append(
                        {
                            "type": "video",
                            "url": b["url"],
                            "caption": b.get("caption"),
                            "embed_kind": b.get("embed_kind"),
                            "provider": b.get("provider"),
                            "source": "article_flow",
                            "confidence": "high",
                        }
                    )
    base_metrics = _extract_metrics_from_payload(source_type, data, parsed_comment_total)
    if is_facebook:
        metrics = _merge_fb_metrics(base_metrics, fb_html_engagement, parsed_comment_total)
    else:
        metrics = base_metrics
    if social_bundle and isinstance(social_bundle.get("metrics"), dict):
        sm = social_bundle["metrics"]
        metrics = dict(metrics)
        if sm.get("likes") is not None:
            metrics["likes"] = sm["likes"]
        if sm.get("comments") is not None:
            metrics["comments"] = max(int(sm["comments"]), int(metrics.get("comments") or 0), parsed_comment_total)
        elif parsed_comment_total:
            metrics["comments"] = max(int(metrics.get("comments") or 0), parsed_comment_total)
        if sm.get("shares") is not None:
            metrics["shares"] = sm["shares"]
        if sm.get("views") is not None:
            metrics["views"] = sm["views"]
        if sm.get("saves") is not None:
            metrics["saves"] = sm["saves"]
    if insufficient_main_content:
        quality = _facebook_poor_quality_response(
            page_type=fb_page_type or "unknown",
            reasons=fb_content_reasons,
            preview_title=fb_preview_title,
            original_url=original_url,
            final_url=url,
        )
        if fb_og_excerpt and len(fb_og_excerpt.strip()) >= 40:
            quality["official_excerpt"] = fb_og_excerpt[:4000]
            quality["official_excerpt_source"] = "og:description"
        crawl_status = "partial" if fb_preview_title or all_comments or (fb_og_excerpt and len(fb_og_excerpt.strip()) >= 40) else "failed"
    else:
        quality = _data_quality_status("success", content_text, all_comments or [], media, source_type)
        if isinstance(quality, dict):
            quality.setdefault("failure_reason", None)
        crawl_status = "partial" if quality.get("status") in {"partial", "missing_content"} else "success"

    if is_facebook and wall_no_comments and isinstance(quality, dict):
        quality["failure_reason"] = "login_required" if has_fb_cookie else "needs_cookie"
        quality["message"] = (
            "Không lấy được bình luận — có thể cookie/session hết hạn hoặc Facebook chặn trình duyệt tự động."
            if has_fb_cookie
            else "Không lấy được bình luận — cần FACEBOOK_COOKIE (hoặc FACEBOOK_STORAGE_STATE) trong môi trường local."
        )
        if quality.get("status") == "complete":
            quality["status"] = "partial"
            quality["tier"] = "partial"
        crawl_status = "partial"

    norm_comments_list = [_normalize_url_comment_row(c, i) for i, c in enumerate((all_comments or [])[:mc])]
    hint_total = None
    if is_facebook and fb_html_engagement:
        hint_total = fb_html_engagement.get("comments_count_hint")
    partial_note = None
    if hint_total and parsed_comment_total < int(hint_total):
        partial_note = (
            f"Chỉ trích xuất được {parsed_comment_total}/{int(hint_total)} bình luận "
            "(giới hạn thời gian crawl hoặc lazy-load của Facebook)."
        )
    if not partial_note and social_bundle:
        if not social_bundle.get("json_post_matched"):
            partial_note = (
                "Không khớp JSON nhúng rõ trong HTML — caption/metrics lấy từ OG hoặc crawl; "
                "bình luận phụ thuộc đăng nhập/scroll của Instagram/TikTok."
            )
        elif social_bundle.get("og_used_for_body"):
            partial_note = "Phần thân bài chủ yếu từ og:description/preview — có thể ngắn hơn trên app."
    comments_meta_payload = {
        "parsed_total": parsed_comment_total,
        "returned": len(norm_comments_list),
        "limit": mc,
        "truncated": parsed_comment_total > mc,
        "ui_total_hint": hint_total,
        "partial_note": partial_note,
    }
    article_payload = {
        "title": title,
        "main_content": (content_text or "")[: min(len(content_text or ""), payload.max_chars or 6000)],
        "excerpt": fb_og_excerpt if is_facebook and fb_og_excerpt else None,
        "excerpt_source": ("og:description" if is_facebook and fb_og_excerpt else None),
        "published_at": None,
        "original_url": original_url,
        "final_url": url,
        "canonical_url": url,
        "metrics": metrics,
        "social_signals": (
            {
                "json_embed_match": bool(social_bundle.get("json_post_matched")),
                "og_fallback_body": bool(social_bundle.get("og_used_for_body")),
            }
            if social_bundle
            else None
        ),
    }
    risk_detail = score_content_risk(
        sentiment=content_sentiment,
        negative_ratio=(comments_summary or {}).get("negative_ratio", 0) / 100,
        comment_count=(comments_summary or {}).get("total", 0),
        reaction_count=int((metrics or {}).get("likes") or 0),
        share_count=int((metrics or {}).get("shares") or 0),
        text=content_text,
    )
    ai_analysis = _build_ai_analysis(
        title=title,
        content_text=content_text,
        comments=all_comments or [],
        comments_summary=comments_summary,
        sentiment=content_sentiment,
        sentiment_score=content_score,
        emotion=emotion_data.get("label"),
        risk_level=risk_level,
        risk_score=risk_score,
        risk_reasons=risk_detail.get("reasons", []),
        ai_summary=ai_summary,
        recommendation=recommendation,
        insufficient_data=insufficient_main_content,
        metadata_preview=fb_preview_title if insufficient_main_content else None,
        source_type=source_type,
    )
    if (
        not insufficient_main_content
        and len((content_text or "").strip()) >= 55
        and isinstance(quality, dict)
        and quality.get("tier") != "poor"
    ):
        enriched = generate_structured_url_analysis(
            platform=source_type,
            title=title,
            main_content=content_text or "",
            metrics=metrics or {},
            comments=norm_comments_list,
            data_quality_tier=str(quality.get("tier") or "partial"),
        )
        if enriched:
            ai_analysis["summary"] = enriched["summary"]
            ai_analysis["executive_summary"] = enriched["summary"][:900]
            ai_analysis["summary_lines"] = _split_summary_sentences(enriched["summary"], limit=6)
            if enriched.get("key_points"):
                ai_analysis["key_points"] = enriched["key_points"]
            ai_analysis["sentiment_main_llm"] = enriched.get("sentiment_main_llm")
            ai_analysis["sentiment_comments_overview"] = enriched.get("sentiment_comments_overview")
            if enriched.get("risk_note_llm"):
                ai_analysis["risk_note_llm"] = enriched.get("risk_note_llm")
            if enriched.get("suggested_actions_llm"):
                ai_analysis["suggested_actions_llm"] = enriched.get("suggested_actions_llm")
            ai_summary = enriched["summary"]

    source_name = None
    if facebook_meta:
        source_name = facebook_meta.get("page_name")
    elif source_type == "news":
        source_name = urlparse(url).netloc.replace("www.", "")
    else:
        source_name = (data.get("title") or "").strip()[:120] if isinstance(data, dict) else None

    result = UrlAnalyzeResult(
        success=True,
        crawl_status=crawl_status,
        message=(
            "Phân tích hoàn tất."
            if crawl_status == "success"
            else (quality.get("message") if isinstance(quality, dict) else "Đã phân tích được một phần dữ liệu; xem Data Quality để biết phần thiếu.")
        ),
        url=url,
        title=title,
        content_preview=content_text[:500],
        ai_summary=ai_summary,
        sentiment=content_sentiment,
        sentiment_score=content_score,
        emotion=emotion_data.get("label"),
        keywords=keywords,
        negative_sentences=negative_sentences[:5],
        source_type=source_type,
        facebook_meta=facebook_meta,
        comments=norm_comments_list if norm_comments_list else None,
        comments_sentiment_summary=comments_summary,
        comments_meta=comments_meta_payload,
        ai_trend_summary=trend_summary,
        ai_recommendation=recommendation,
        risk_level=risk_level,
        risk_score=risk_score,
        notable_comments=notable if notable else None,
        negative_alert=negative_alert,
        comment_insights=comment_insights,
        source_info={
            "url": url,
            "original_url": original_url,
            "final_url": url,
            "canonical_url": url,
            "platform": source_type,
            "platform_type": _platform_type_for_response(source_type),
            "source_type": source_type,
            "source_name": source_name,
            "page_name": source_name if is_facebook else None,
            "author": None,
            "published_at": None,
            "crawled_at": datetime.utcnow().isoformat(),
            "crawl_status": crawl_status,
            "data_quality": quality.get("status") if isinstance(quality, dict) else None,
            "data_quality_label": quality.get("status") if isinstance(quality, dict) else None,
            "failure_reason": quality.get("failure_reason") if isinstance(quality, dict) else None,
            "facebook_page_type": fb_page_type if is_facebook else None,
            "data_quality_tier": quality.get("tier") if isinstance(quality, dict) else None,
            "social_crawl": (
                {
                    "json_embed_match": bool(social_bundle.get("json_post_matched")),
                    "og_fallback_body": bool(social_bundle.get("og_used_for_body")),
                }
                if social_bundle
                else None
            ),
        },
        content={
            "title": title,
            "article_flow": article_flow if source_type in {"news", "web"} else [],
            "main_text": content_text[: min(len(content_text), payload.max_chars or 6000)],
            "preview": content_text[:500],
            "title_preview": fb_preview_title if is_facebook and fb_preview_title else None,
            "excerpt": fb_og_excerpt if is_facebook and fb_og_excerpt else None,
            "excerpt_source": ("og:description" if is_facebook and fb_og_excerpt else None),
            "original_url": original_url,
            "final_url": url,
            "canonical_url": url,
            "has_main_content": bool(content_text and len((content_text or "").strip()) >= 80 and not insufficient_main_content),
            "content_note": (
                quality.get("message")
                if insufficient_main_content and isinstance(quality, dict)
                else "Chưa trích xuất đủ nội dung chính, phần phân tích có thể dựa nhiều hơn vào bình luận."
                if len((content_text or "").strip()) < 80 and all_comments
                else None
            ),
        },
        article=article_payload,
        media=media,
        metrics=metrics,
        ai_analysis=ai_analysis,
        data_quality=quality,
    )
    result.history_id = _persist_url_history(current_user.id, result)
    return result
