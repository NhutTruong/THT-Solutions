"""
Crawl e-commerce (mock) and run sentiment analysis.
This is a lightweight placeholder to keep the demo working without external blockers.
"""
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
import logging
import random
import urllib.parse
import base64
import unicodedata
import time
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from bs4 import BeautifulSoup
import requests
import feedparser
import re
from html import unescape
from urllib.parse import urlparse

from backend.auth import get_current_active_user
from backend.database import get_db
from backend.utils.ai_service import analyze_sentiment, analyze_sentiment_async
from backend.utils.crawl4ai_runner import crawl4ai_url, Crawl4aiError, expand_facebook_share_url
from backend.utils.topic_rules import match_topic
from backend.utils.topic_market_filters import (
    topic_implies_gold_market as _monitoring_topic_implies_gold_market,
    text_implies_education_admissions_noise as _candidate_text_implies_education_or_admissions_noise,
)
from backend.models import Topic, NewsArticle
import json
from uuid import uuid4
from backend.schemas import (
    CrawlEcomRequest,
    CrawlResultOut,
    CrawlUrlRequest,
    CrawlRssRequest,
    Crawl4aiUrlRequest,
    CrawlReviewRequest,
    CrawlReviewOut,
    SocialIngestRequest,
    CrawlRunRequest,
    CrawlRunResponseOut,
    CommentSummaryOut,
    CommentOut,
    MonitoringSetupRequest,
    MonitoringSetupOut,
    MonitoringTopicOut,
    MonitoringTopicDetailOut,
    MonitoringArticleOut,
    MonitoringCommentOut,
    CrawlRunDebugOut,
)
from backend.models import User, AnalysisHistory, Comment, CrawlRun
from backend.services.crawl_service import run_crawl, summarize_article_content, analyze_comment_trends
from backend.utils.text_processing import parse_sensitive_keywords, clean_article_text, content_hash, strip_html
from backend.utils.text_processing import extract_keywords as extract_user_keywords
from backend.config import settings

router = APIRouter(prefix="/crawl", tags=["Crawl"])
logger = logging.getLogger("backend.api.crawl")

SUPPORTED_PLATFORMS = {"facebook", "youtube", "tiktok", "news"}

def _youtube_api_available() -> bool:
    try:
        from backend.services.youtube_service import is_youtube_configured
        return is_youtube_configured()
    except Exception:
        return False
NEWS_ALLOWED_HOSTS = {
    "tuoitre.vn", "vnexpress.net", "dantri.com.vn",
    "thanhnien.vn", "cafef.vn", "vietnamnet.vn",
    "nld.com.vn", "nhandan.vn", "laodong.vn",
    "zingnews.vn", "vov.vn", "baotintuc.vn",
    "tienphong.vn", "vtv.vn", "news.vtv.vn",
    "baomoi.com", "baomoi.com.vn", "doisongphapluat.com",
    "plo.vn", "sggp.org.vn", "kenh14.vn",
    # International sources (fallback for niche/global topics)
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk",
    "cnn.com", "theguardian.com", "aljazeera.com",
    "espn.com", "skysports.com", "goal.com",
    "nypost.com",
}

NEWS_SOURCE_ALIASES: dict[str, str] = {
    "tuoitre": "tuoitre.vn",
    "tuoi tre": "tuoitre.vn",
    "tuoitre.vn": "tuoitre.vn",
    "dantri": "dantri.com.vn",
    "dan tri": "dantri.com.vn",
    "dantri.com.vn": "dantri.com.vn",
    "vnexpress": "vnexpress.net",
    "vn express": "vnexpress.net",
    "vnexpress.net": "vnexpress.net",
    "vietnamnet": "vietnamnet.vn",
    "vietnam net": "vietnamnet.vn",
    "vietnamnet.vn": "vietnamnet.vn",
    "nhan dan": "nhandan.vn",
    "bao nhan dan": "nhandan.vn",
    "nhandan": "nhandan.vn",
    "nhandan.vn": "nhandan.vn",
    "tuoi tre": "tuoitre.vn",
    "thanh nien": "thanhnien.vn",
    "thanhnien": "thanhnien.vn",
    "thanhnien.vn": "thanhnien.vn",
    "lao dong": "laodong.vn",
    "laodong": "laodong.vn",
    "laodong.vn": "laodong.vn",
    "tien phong": "tienphong.vn",
    "tienphong": "tienphong.vn",
    "tienphong.vn": "tienphong.vn",
    "vov": "vov.vn",
    "vov.vn": "vov.vn",
    "vtv": "vtv.vn",
    "vtv.vn": "vtv.vn",
    "news.vtv.vn": "vtv.vn",
    "bao moi": "baomoi.com",
    "baomoi": "baomoi.com",
    "baomoi.com": "baomoi.com",
    "baomoi.com.vn": "baomoi.com",
    "zing": "zingnews.vn",
    "zing news": "zingnews.vn",
    "zingnews": "zingnews.vn",
    "zingnews.vn": "zingnews.vn",
    "cafef": "cafef.vn",
    "cafef.vn": "cafef.vn",
    "doi song phap luat": "doisongphapluat.com",
    "doisongphapluat": "doisongphapluat.com",
    "doisongphapluat.com": "doisongphapluat.com",
}

TOPIC_DESC_PREFIX = "Giám sát tự động cho chủ đề:"
TOPIC_NEWS_HOSTS_MARKER = "[NEWS_HOSTS:"
TOPIC_NEWS_SCOPE_MARKER = "[NEWS_SCOPE:"

VN_NEWS_RSS_FEEDS: dict[str, list[str]] = {
    "vnexpress.net": [
        "https://vnexpress.net/rss/tin-moi-nhat.rss",
        "https://vnexpress.net/rss/thoi-su.rss",
        "https://vnexpress.net/rss/kinh-doanh.rss",
        "https://vnexpress.net/rss/the-gioi.rss",
        "https://vnexpress.net/rss/the-thao.rss",
        "https://vnexpress.net/rss/giao-duc.rss",
        "https://vnexpress.net/rss/suc-khoe.rss",
    ],
    "tuoitre.vn": [
        "https://tuoitre.vn/rss/tin-moi-nhat.rss",
        "https://tuoitre.vn/rss/thoi-su.rss",
        "https://tuoitre.vn/rss/the-gioi.rss",
        "https://tuoitre.vn/rss/kinh-doanh.rss",
        "https://tuoitre.vn/rss/the-thao.rss",
    ],
    "dantri.com.vn": [
        "https://dantri.com.vn/rss/home.rss",
        "https://dantri.com.vn/rss/su-kien.rss",
        "https://dantri.com.vn/rss/kinh-doanh.rss",
        "https://dantri.com.vn/rss/the-thao.rss",
    ],
    "thanhnien.vn": [
        "https://thanhnien.vn/rss/home.rss",
        "https://thanhnien.vn/rss/thoi-su.rss",
        "https://thanhnien.vn/rss/kinh-te.rss",
        "https://thanhnien.vn/rss/the-thao.rss",
    ],
    "vietnamnet.vn": [
        "https://vietnamnet.vn/rss/tin-moi-nhat.rss",
    ],
    "cafef.vn": [
        "https://cafef.vn/rss/home.rss",
        "https://cafef.vn/rss/kinh-doanh.rss",
    ],
    "nhandan.vn": [
        "https://nhandan.vn/rss/home.rss",
    ],
    "laodong.vn": [
        "https://laodong.vn/rss/home.ldo",
    ],
    "tienphong.vn": [
        "https://tienphong.vn/rss/home.rss",
    ],
    "vov.vn": [
        "https://vov.vn/rss/home.rss",
    ],
    "vtv.vn": [
        "https://vtv.vn/rss/trang-chu.rss",
    ],
    "baomoi.com": [
        "https://baomoi.com/rss/home.rss",
    ],
    "zingnews.vn": [
        "https://zingnews.vn/rss.html",
        "https://zingnews.vn/the-thao.rss",
    ],
    "doisongphapluat.com": [
        "https://www.doisongphapluat.com/rss/home.rss",
    ],
}

# Giám sát báo tự động: các báo có RSS trong VN_NEWS_RSS_FEEDS và nằm trong NEWS_ALLOWED_HOSTS (đa nguồn VN, đồng bộ RSS + allowlist).
AUTO_MONITOR_NEWS_HOSTS: tuple[str, ...] = tuple(
    sorted(h for h in VN_NEWS_RSS_FEEDS if h in NEWS_ALLOWED_HOSTS)
)


def is_auto_monitor_news_host(host: str) -> bool:
    """True nếu host (thường đã bỏ www.) khớp một phần tử AUTO_MONITOR_NEWS_HOSTS hoặc subdomain của nó."""
    base = (host or "").replace("www.", "").lower().strip()
    if not base:
        return False
    for allowed in AUTO_MONITOR_NEWS_HOSTS:
        al = allowed.lower()
        if base == al or base.endswith("." + al):
            return True
    return False


# Mặc định khi client không gửi / không parse được nguồn báo từ mô tả chủ đề.
DEFAULT_MONITORING_NEWS_SOURCES: tuple[str, ...] = ("tuoitre.vn",)


GLOBAL_NEWS_RSS_FEEDS: dict[str, list[str]] = {
    "reuters.com": [
        "https://feeds.reuters.com/reuters/topNews",
        "https://feeds.reuters.com/reuters/worldNews",
        "https://feeds.reuters.com/reuters/businessNews",
    ],
    "apnews.com": [
        "https://apnews.com/hub/apf-topnews?output=1",
        "https://apnews.com/hub/sports?output=1",
    ],
    "bbc.com": [
        "http://feeds.bbci.co.uk/news/rss.xml",
        "http://feeds.bbci.co.uk/sport/rss.xml?edition=uk",
    ],
    "cnn.com": [
        "http://rss.cnn.com/rss/edition.rss",
        "http://rss.cnn.com/rss/edition_sport.rss",
    ],
    "theguardian.com": [
        "https://www.theguardian.com/world/rss",
        "https://www.theguardian.com/football/rss",
    ],
    "aljazeera.com": [
        "https://www.aljazeera.com/xml/rss/all.xml",
    ],
    "espn.com": [
        "https://www.espn.com/espn/rss/news",
    ],
    "skysports.com": [
        "https://www.skysports.com/rss/12040",
    ],
    "nypost.com": [
        "https://nypost.com/feed/",
        "https://nypost.com/sports/feed/",
    ],
}

BLOCKED_NEWS_HOST_KEYWORDS = {
    "facebook.com", "fb.com", "youtube.com", "youtu.be",
    "tiktok.com", "instagram.com", "twitter.com", "x.com",
    "pinterest.com",
}

EN_HINT_WORDS = {
    "premier", "league", "manchester", "city", "united", "arsenal", "chelsea",
    "liverpool", "tottenham", "newcastle", "sports", "fuel", "oil", "price",
}

WEAK_INTENT_WORDS = {
    "mua", "ban", "bán", "muon", "muốn", "can", "cần", "tim", "tìm", "xem",
    "hoi", "hỏi", "tu", "tư", "van", "vấn", "review", "reivew", "so", "sơ",
    "sanh", "sánh", "gia", "giá", "tot", "tốt", "nhat", "nhất",
}
NOISY_SINGLE_TOPIC_TOKENS = {
    # Từ đơn rất chung, dễ làm relevance lệch sang bài không liên quan.
    "chinh", "sach", "thi", "truong", "nang", "luong", "gioi",
}
WEATHER_HINT_WORDS = {
    "thoi", "thời", "tiet", "tiết", "du", "dự", "bao", "báo", "mua", "mưa",
    "bao", "bão", "nhiet", "nhiệt", "do", "độ", "ap", "áp", "thap", "thấp",
}
AUTO_HINT_WORDS = {
    "xe", "oto", "ô", "tô", "car", "sedan", "suv", "crossover",
    "vinfast", "toyota", "honda", "mazda", "kia", "hyundai", "ford",
    "mercedes", "bmw", "audi",
}

FOOTBALL_HINT_WORDS = {
    "bóng đá", "bong da", "football", "fifa", "afc", "vff",
    "đội tuyển", "doi tuyen",
    "v-league", "vleague", "v league", "sea games", "asian cup",
    "hlv", "cầu thủ", "cau thu", "bàn thắng", "ban thang",
    # Không dùng "viet nam" — mọi bài trong nước đều có, khiến bài thời tiết bị tính nhầm là “bóng đá”.
}


def _compose_effective_monitoring_query(topic_name: str | None, topic_query: str | None) -> str:
    """Gộp tên chủ đề + mô tả quan tâm — cả hai đều là tín hiệu tìm bài (trước đây chỉ dùng textarea)."""
    parts: list[str] = []
    for raw in (topic_name or "", topic_query or ""):
        s = (raw or "").strip()
        if s:
            parts.append(s)
    if not parts:
        return ""
    return ". ".join(parts) if len(parts) > 1 else parts[0]


def _monitoring_topic_implies_sports(topic_query: str) -> bool:
    t = _fold_text(topic_query or "")
    if not t:
        return False
    markers = (
        "the thao", "bong da", "sea games", "v league", "vleague", "aff cup",
        "doi tuyen", "champions league", "ngoai hang", "premier league",
        "tennis", "marathon", "olympic", "world cup", "euro", "giai dau",
        "tran dau", "vff", "afc cup", "bundesliga", "serie a", "la liga",
    )
    return any(m in t for m in markers)


def _monitoring_topic_implies_cyber(topic_query: str) -> bool:
    """Chủ đề an ninh mạng / lừa đảo trực tuyến — RSS hay khớp 1 từ token, tránh lọc quá chặt."""
    t = _fold_text(topic_query or "")
    if not t:
        return False
    markers = (
        "lua dao", "tan cong mang", "an ninh so", "an ninh mang", "toi pham cong nghe",
        "lua dao truc tuyen", "lua dao online", "mang xa hoi", "hack", "phishing",
        "bao mat", "du lieu ca nhan", "gian lan truc tuyen",
    )
    return any(m in t for m in markers)


def _candidate_text_implies_weather_forecast(text: str) -> bool:
    """Tiêu đề/Summary kiểu dự báo — không dùng làm bài thể thao."""
    c = _fold_text(text or "")
    return bool(c) and ("thoi tiet" in c or "du bao thoi tiet" in c)


def _exclude_news_candidate_for_topic(topic_query: str, candidate_text: str) -> bool:
    """True → bỏ candidate (vd. chủ đề thể thao nhưng tiêu đề thời tiết)."""
    if not (topic_query or "").strip():
        return False
    if _monitoring_topic_implies_gold_market(topic_query):
        if _candidate_text_implies_education_or_admissions_noise(candidate_text):
            return True
    if not _monitoring_topic_implies_sports(topic_query):
        return False
    return _candidate_text_implies_weather_forecast(candidate_text)


def _normalize_news_sources(news_sources: list[str] | None) -> list[str]:
    hosts: list[str] = []
    seen: set[str] = set()
    for src in news_sources or []:
        raw = (src or "").strip().lower()
        if not raw:
            continue
        host = NEWS_SOURCE_ALIASES.get(raw, raw.replace("www.", ""))
        if host in NEWS_ALLOWED_HOSTS and host not in seen:
            seen.add(host)
            hosts.append(host)
    return hosts


def monitoring_news_hosts_for_topic_setup(raw: list[str] | None) -> list[str]:
    """Nguồn báo khi thiết lập giám sát (news): theo payload; rỗng → chỉ tuoitre.vn."""
    hosts = _normalize_news_sources(raw)
    return list(hosts) if hosts else list(DEFAULT_MONITORING_NEWS_SOURCES)


def _is_vnexpress_only_mode(platforms: list[str], news_hosts: list[str]) -> bool:
    normalized_platforms = [(p or "").strip().lower() for p in (platforms or []) if (p or "").strip()]
    if normalized_platforms != ["news"]:
        return False
    hosts = [(h or "").strip().lower().replace("www.", "") for h in (news_hosts or []) if (h or "").strip()]
    if not hosts:
        return False
    return all(h == "vnexpress.net" for h in hosts)


def _stable_news_target_count(requested_max_urls: int | None, vnexpress_only_mode: bool) -> int:
    # Commercial mode: news-only flow should aim for at least 30 latest articles.
    if vnexpress_only_mode:
        return 30
    return max(30, min(30, int(requested_max_urls or 30)))


COMMENT_RICH_NEWS_HOSTS = {"tuoitre.vn", "vnexpress.net", "dantri.com.vn", "thanhnien.vn"}


def _comment_host_priority_bonus(host: str) -> float:
    normalized = (host or "").strip().lower().replace("www.", "")
    return 0.12 if normalized in COMMENT_RICH_NEWS_HOSTS else 0.0


def _extract_news_hosts_from_query_text(text: str) -> list[str]:
    folded = _fold_text(text or "")
    out: list[str] = []
    seen: set[str] = set()
    for alias, host in NEWS_SOURCE_ALIASES.items():
        if _fold_text(alias) in folded and host not in seen:
            seen.add(host)
            out.append(host)
    return out


def _topic_query_text_from_description(description: str, fallback: str) -> str:
    desc = (description or "").strip()
    if desc.lower().startswith(TOPIC_DESC_PREFIX.lower()):
        suffix = desc[len(TOPIC_DESC_PREFIX):].strip()
        if suffix:
            marker_positions = [
                pos for pos in (
                    suffix.find(TOPIC_NEWS_HOSTS_MARKER),
                    suffix.find(TOPIC_NEWS_SCOPE_MARKER),
                ) if pos >= 0
            ]
            if marker_positions:
                suffix = suffix[:min(marker_positions)].strip()
            return suffix
    return fallback


def _news_hosts_from_topic_description(description: str) -> list[str]:
    desc = (description or "").strip()
    if TOPIC_NEWS_HOSTS_MARKER not in desc:
        return []
    try:
        raw = desc.split(TOPIC_NEWS_HOSTS_MARKER, 1)[1]
        raw = raw.split("]", 1)[0]
    except Exception:
        return []
    values = [v.strip() for v in raw.split(",") if v.strip()]
    return _normalize_news_sources(values)


def _normalize_news_scope(scope: str | None) -> str:
    value = (scope or "").strip().lower()
    if value in {"vn", "global", "auto"}:
        return value
    return "auto"


def _news_scope_from_topic_description(description: str) -> str:
    desc = (description or "").strip()
    if TOPIC_NEWS_SCOPE_MARKER not in desc:
        return "auto"
    try:
        raw = desc.split(TOPIC_NEWS_SCOPE_MARKER, 1)[1]
        raw = raw.split("]", 1)[0].strip().lower()
    except Exception:
        return "auto"
    return _normalize_news_scope(raw)


def _compose_topic_description(topic_query: str, news_hosts: list[str] | None, news_scope: str = "auto") -> str:
    desc = f"{TOPIC_DESC_PREFIX} {topic_query.strip()}"
    hosts = _normalize_news_sources(news_hosts)
    if hosts:
        desc += f" {TOPIC_NEWS_HOSTS_MARKER}{','.join(hosts)}]"
    scope = _normalize_news_scope(news_scope)
    if scope != "auto":
        desc += f" {TOPIC_NEWS_SCOPE_MARKER}{scope}]"
    return desc


def _vn_tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9\u00c0-\u1ef9]+", (text or "").lower()) if t]


def _fold_text(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def _strong_topic_tokens(topic_query: str) -> list[str]:
    tokens = _vn_tokens(topic_query)
    strong = []
    for token in tokens:
        if token in WEAK_INTENT_WORDS:
            continue
        # Giữ token ngắn quan trọng như "xe", "ô", "tô"
        if len(token) >= 3 or token in {"xe", "ô", "tô", "đá", "da"}:
            strong.append(token)
    if "ô" in strong and "tô" in strong and "oto" not in strong:
        strong.append("oto")
    return strong


def _expand_topic_phrases(topic_query: str) -> list[str]:
    strong = _strong_topic_tokens(topic_query)
    phrases: list[str] = []
    if len(strong) >= 2:
        phrases.append(" ".join(strong[:2]))
    if len(strong) >= 3:
        phrases.append(" ".join(strong[:3]))
    joined = " ".join(strong)
    if ("oto" in joined or "ô tô" in joined or ("xe" in strong and "tô" in strong)):
        phrases.extend(["xe ô tô", "ô tô", "xe hơi"])
    # Dedup keep order
    out: list[str] = []
    seen = set()
    for p in phrases:
        key = p.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(p.strip())
    return out


def _is_noisy_single_topic_token(token: str) -> bool:
    folded = _fold_text((token or "").strip())
    return bool(folded) and (folded in WEAK_INTENT_WORDS or folded in NOISY_SINGLE_TOPIC_TOKENS)


def _topic_relevance_score(candidate_text: str, topic_query: str, keywords: list[str]) -> float:
    hay = (candidate_text or "").lower()
    hay_fold = _fold_text(hay)
    if not hay:
        return 0.0

    topic_tokens = _strong_topic_tokens(topic_query)
    keyword_phrases = []
    for raw in keywords or []:
        k = (raw or "").lower().strip()
        if len(k) < 3:
            continue
        if " " not in k and _is_noisy_single_topic_token(k):
            continue
        keyword_phrases.append(k)

    token_hits = 0
    for token in set(topic_tokens):
        token_fold = _fold_text(token)
        if token in hay or (token_fold and token_fold in hay_fold):
            token_hits += 1
    token_ratio = token_hits / max(1, len(set(topic_tokens))) if topic_tokens else 0.0

    phrase_hits = 0
    for phrase in keyword_phrases[:6]:
        phrase_fold = _fold_text(phrase)
        if phrase in hay or (phrase_fold and phrase_fold in hay_fold):
            phrase_hits += 1
    phrase_ratio = phrase_hits / max(1, min(6, len(keyword_phrases))) if keyword_phrases else 0.0

    # Ưu tiên độ khớp semantic theo chủ đề người dùng nhập
    score = (token_ratio * 0.6) + (phrase_ratio * 0.4)

    topic_fold = _fold_text(topic_query)
    has_auto_intent = any(h in topic_fold for h in {_fold_text(x) for x in AUTO_HINT_WORDS})
    has_auto_candidate = any(_fold_text(h) in hay_fold for h in AUTO_HINT_WORDS)
    has_weather_candidate = any(_fold_text(h) in hay_fold for h in WEATHER_HINT_WORDS)
    if has_auto_intent and has_weather_candidate and not has_auto_candidate:
        score *= 0.15
    elif has_auto_intent and not has_auto_candidate:
        score *= 0.55

    # Intent chuyên biệt cho bóng đá Việt Nam: hạ điểm mạnh nếu bài không chứa từ khóa bóng đá.
    has_football_intent = any(h in topic_fold for h in {"bong da", "football", "doi tuyen", "v league", "vleague"})
    if has_football_intent:
        has_football_candidate = any(_fold_text(h) in hay_fold for h in FOOTBALL_HINT_WORDS)
        if not has_football_candidate:
            score *= 0.18

    return max(0.0, min(1.0, score))


def _normalize_interest_keywords(topic_query: str) -> list[str]:
    base = (topic_query or "").strip()
    if not base:
        return []
    extracted = extract_user_keywords(base, limit=8) or []
    expanded_phrases = _expand_topic_phrases(base)
    folded = _fold_text(base)
    synonym_boost: list[str] = []
    if "ngoai hang anh" in folded or "premier league" in folded:
        synonym_boost.extend(["ngoại hạng anh", "premier league", "epl", "english premier league"])
    if "muay thai" in folded:
        synonym_boost.extend(["muay thai", "thai boxing", "combat sports"])
    if "gia xang" in folded or "xang dau" in folded:
        synonym_boost.extend(["giá xăng", "xăng dầu", "petrol price", "oil price"])
    if "the thao" in folded:
        synonym_boost.extend(["thể thao", "sports"])
    if "the thao" in folded or "bong da" in folded:
        synonym_boost.extend(["vff", "đội tuyển", "sea games", "aff cup", "v-league", "v league"])
    if _monitoring_topic_implies_cyber(base):
        synonym_boost.extend(
            [
                "lừa đảo", "lừa đảo online", "an ninh mạng", "tấn công mạng", "mạng xã hội",
                "bảo mật", "dữ liệu", "phishing", "scam", "gian lận", "hack", "tội phạm công nghệ",
            ]
        )
    if _monitoring_topic_implies_gold_market(base):
        synonym_boost.extend(
            [
                "giá vàng",
                "giá vàng miếng",
                "SJC",
                "thị trường vàng",
                "giá vàng thế giới",
                "tỷ giá vàng",
                "ounce",
                "kitco",
            ]
        )
    if "chien tranh" in folded and "the gioi" in folded:
        synonym_boost.extend(
            ["ukraine", "nga", "xung dot", "trung dong", "israel", "hamas", "gaza", "dai loan"]
        )
    # Luôn ưu tiên cụm chủ đề đầy đủ trước
    merged = [base] + synonym_boost + expanded_phrases + extracted
    # Preserve order and deduplicate
    seen = set()
    result = []
    for kw in merged:
        key = kw.lower().strip()
        if not key:
            continue
        # Bỏ keyword quá yếu kiểu "mua", "xem", "giá" gây lệch chủ đề
        if " " not in key and _is_noisy_single_topic_token(key):
            continue
        if key and key not in seen:
            seen.add(key)
            result.append(kw.strip())
    return result[:8]


def _detect_query_language(topic_query: str) -> str:
    text = (topic_query or "").strip()
    if not text:
        return "vi"
    lower = text.lower()
    folded = _fold_text(lower)
    vi_markers = ["ă", "â", "ê", "ô", "ơ", "ư", "đ", "á", "à", "ả", "ã", "ạ", "ị", "ụ", "ệ", "ộ"]
    has_vi_diacritic = any(ch in lower for ch in vi_markers)
    tokens = [t for t in re.findall(r"[a-zA-Z]+", lower) if len(t) >= 2]
    en_hits = sum(1 for t in tokens if t in EN_HINT_WORDS)
    vi_phrase_hits = 0
    for phrase in ["ngoai hang anh", "gia xang", "the thao", "bong da", "viet nam"]:
        if phrase in folded:
            vi_phrase_hits += 1
    if has_vi_diacritic or vi_phrase_hits >= 2:
        return "vi"
    if en_hits >= 1 and vi_phrase_hits == 0:
        return "en"
    return "mixed"


def _build_news_query_variants(topic_query: str) -> list[str]:
    base = (topic_query or "").strip()
    if not base:
        return []
    folded = _fold_text(base)
    lang = _detect_query_language(base)
    variants: list[str] = [base]
    if "ngoai hang anh" in folded or "premier league" in folded or "epl" in folded:
        variants.extend(["Premier League", "English Premier League", "EPL"])
    if "muay thai" in folded:
        variants.extend(["Muay Thai", "Thai boxing"])
    if "gia xang" in folded or "xang dau" in folded:
        variants.extend(["giá xăng dầu", "petrol price", "oil price"])
    if lang == "en":
        variants.extend([f"{base} latest news", f"{base} breaking news"])
    elif lang == "vi":
        variants.extend([f"{base} tin mới", f"{base} báo chí"])
    else:
        variants.extend([f"{base} latest news", f"{base} tin mới"])
    if _monitoring_topic_implies_gold_market(base):
        variants.extend(
            [
                "giá vàng SJC",
                "giá vàng miếng",
                "thị trường vàng",
                "tỷ giá vàng thế giới",
                "giá vàng hôm nay",
            ]
        )

    # Dedup keep order
    out: list[str] = []
    seen: set[str] = set()
    for q in variants:
        k = q.strip().lower()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(q.strip())
    return out[:8]


def _platform_queries(keywords: list[str], platforms: list[str]) -> list[str]:
    queries: list[str] = []
    for kw in keywords:
        for platform in platforms:
            if platform == "news":
                queries.append(kw)
            elif platform == "facebook":
                queries.append(f"{kw} facebook")
            elif platform == "youtube":
                queries.append(f"{kw} youtube")
            elif platform == "tiktok":
                queries.append(f"{kw} tiktok")
    # Dedup keep order
    seen = set()
    out = []
    for q in queries:
        k = q.lower().strip()
        if k not in seen:
            seen.add(k)
            out.append(q)
    return out


SOURCE_AUTHORITY_SCORE = {
    "vnexpress.net": 1.0,
    "tuoitre.vn": 1.0,
    "dantri.com.vn": 0.95,
    "thanhnien.vn": 0.92,
    "cafef.vn": 0.9,
    "vietnamnet.vn": 0.9,
    "youtube.com": 0.85,
    "facebook.com": 0.8,
    "tiktok.com": 0.75,
}
SEARCH_ENGINE_HOSTS = {
    "news.google.com", "www.bing.com", "bing.com", "duckduckgo.com", "www.duckduckgo.com",
    "google.com", "www.google.com",
}


def _host_from_url(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").replace("www.", "").lower()
    except Exception:
        return ""


def _decode_bing_redirect_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.netloc or "").lower()
        if "bing.com" not in host or "/ck/a" not in (parsed.path or ""):
            return url
        params = urllib.parse.parse_qs(parsed.query)
        encoded = (params.get("u") or [None])[0]
        if not encoded:
            return url
        if encoded.startswith("a1"):
            encoded = encoded[2:]
        padding = "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode((encoded + padding).encode("utf-8")).decode("utf-8", errors="ignore")
        if decoded.startswith(("http://", "https://")):
            return decoded
    except Exception:
        pass
    return url


def _decode_bing_apiclick_url(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url or "")
        host = (parsed.netloc or "").lower()
        if "bing.com" not in host or "apiclick.aspx" not in (parsed.path or "").lower():
            return url
        params = urllib.parse.parse_qs(parsed.query)
        target = (params.get("url") or [None])[0]
        if not target:
            return url
        decoded = urllib.parse.unquote(target).strip()
        return decoded or url
    except Exception:
        return url


def _resolve_candidate_url(url: str) -> str:
    """
    Resolve redirect URLs (Google News/Bing wrappers) to stable destination URLs.
    """
    if not url:
        return url
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.netloc or "").lower()
        if "news.google.com" in host or "bing.com" in host:
            response = requests.get(
                url,
                timeout=8,
                allow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            final_url = str(response.url or "").strip()
            if final_url.startswith(("http://", "https://")):
                return final_url
    except Exception:
        pass
    return url


def _is_crawlable_candidate(url: str) -> bool:
    lower = (url or "").lower()
    if not lower.startswith(("http://", "https://")):
        return False
    blocked_parts = [
        "/login", "/recover", "/help", "/sharer.php", "/privacy", "/terms",
        "facebook.com/marketplace", "facebook.com/groups/", "/hashtag/",
    ]
    return not any(part in lower for part in blocked_parts)


def _is_news_host_allowed(host: str) -> bool:
    normalized = (host or "").replace("www.", "").lower().strip()
    if not normalized or "." not in normalized:
        return False
    if normalized in SEARCH_ENGINE_HOSTS:
        return False
    if any(k in normalized for k in BLOCKED_NEWS_HOST_KEYWORDS):
        return False
    # Ưu tiên whitelist; nếu không có trong whitelist vẫn cho phép để không bỏ lỡ chủ đề ngách.
    return True


def _is_url_allowed_for_platforms(url: str, platforms: list[str]) -> bool:
    host = _host_from_url(url)
    lower = (url or "").lower()
    pset = {p.lower().strip() for p in (platforms or []) if p}
    if not pset:
        return True
    if "facebook" in pset and ("facebook.com" in host or "fb.com" in host):
        # Chỉ nhận link post/video/permalink để gần hành vi crawl URL thủ công
        if any(part in lower for part in ["/posts/", "/videos/", "permalink", "story.php"]):
            return True
    if "youtube" in pset and ("youtube.com" in host or "youtu.be" in host):
        return True
    if "tiktok" in pset and ("tiktok.com" in host):
        return True
    if "news" in pset and _is_news_host_allowed(host):
        return True
    return False


def _is_url_allowed_for_news_hosts(url: str, news_hosts: list[str] | None) -> bool:
    hosts = _normalize_news_sources(news_hosts)
    if not hosts:
        return True
    host = _host_from_url(url)
    if not host:
        return False
    norm = host.replace("www.", "").lower()
    allowed = {h.replace("www.", "").lower() for h in hosts if h}
    if norm in allowed:
        return True
    # subdomain: ví dụ thethao.tuoitre.vn khi whitelist có tuoitre.vn
    for h in allowed:
        if norm.endswith("." + h):
            return True
    return False


def _prevalidate_urls_by_content(
    urls: list[str],
    *,
    topic_query: str,
    keywords: list[str],
    max_check: int = 8,
    timeout_seconds: int = 10,
    fast_mode: bool = False,
) -> tuple[list[str], list[str]]:
    """
    Kiểm định URL bằng nội dung thực (title + content preview) trước khi đưa vào crawl chính.
    Giúp kết quả tự động sát với crawl URL thủ công hơn.
    """
    if fast_mode:
        # Fast lane for topic setup: skip expensive content probing.
        # Candidate URLs were already scored by metadata relevance.
        picked = urls[: max(1, min(len(urls), max_check))]
        return picked, urls[len(picked):]

    validated: list[str] = []
    rejected: list[str] = []
    for url in urls[:max(1, max_check)]:
        low_probe = (url or "").lower()
        if ("facebook.com" in low_probe or "fb.com" in low_probe) and not getattr(
            settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False
        ):
            rejected.append(url)
            continue
        try:
            data = crawl4ai_url(url, timeout=max(8, int(timeout_seconds)))
            title = (data.get("title") or "").strip()
            markdown = (data.get("markdown") or "").strip()
            content = clean_article_text(markdown)[:1200] if markdown else ""
            hay = f"{title} {content}"
            relevance = _topic_relevance_score(hay, topic_query, keywords)
            if relevance >= 0.32:
                validated.append(url)
            else:
                rejected.append(url)
        except Exception:
            rejected.append(url)
    # Fallback: tránh rỗng hoàn toàn
    if not validated and urls:
        validated = urls[: min(3, len(urls))]
    return validated, rejected


def _recency_score(published_parsed) -> float:
    if not published_parsed:
        return 0.4
    try:
        published_dt = datetime(*published_parsed[:6], tzinfo=timezone.utc)
    except Exception:
        return 0.4
    delta_hours = max(0.0, (datetime.now(timezone.utc) - published_dt).total_seconds() / 3600.0)
    if delta_hours <= 6:
        return 1.0
    if delta_hours <= 24:
        return 0.8
    if delta_hours <= 72:
        return 0.55
    return 0.3


def _keyword_match_score(title: str, query: str) -> float:
    title_l = (title or "").lower()
    title_fold = _fold_text(title_l)
    query_tokens = _strong_topic_tokens(query)
    if not query_tokens:
        query_tokens = [t for t in (query or "").lower().split() if len(t) >= 3]
    if not query_tokens:
        return 0.5

    title_tokens = set(_vn_tokens(title_l))
    title_tokens_fold = {_fold_text(t) for t in title_tokens}
    token_hits = 0
    for token in set(query_tokens):
        tf = _fold_text(token)
        if token in title_tokens or (tf and tf in title_tokens_fold):
            token_hits += 1

    phrase_hits = 0
    phrase_total = 0
    phrase_candidates = []
    for i in range(len(query_tokens) - 1):
        phrase_candidates.append(f"{query_tokens[i]} {query_tokens[i + 1]}".strip())
    phrase_candidates.extend(_expand_topic_phrases(query))
    # dedup keep order
    seen_phrase: set[str] = set()
    for phrase in phrase_candidates:
        if len(phrase) < 5:
            continue
        key = phrase.strip().lower()
        if not key or key in seen_phrase:
            continue
        seen_phrase.add(key)
        phrase_total += 1
        pf = _fold_text(phrase)
        if phrase in title_l or (pf and pf in title_fold):
            phrase_hits += 1

    token_ratio = token_hits / max(1, len(set(query_tokens)))
    phrase_ratio = (phrase_hits / phrase_total) if phrase_total else 0.0
    return min(1.0, 0.1 + (token_ratio * 0.5) + (phrase_ratio * 0.4))


def _parse_feed_with_timeout(url: str, timeout: int = 4):
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=max(2, min(8, int(timeout))),
        )
        resp.raise_for_status()
        return feedparser.parse(resp.content)
    except Exception:
        return feedparser.parse("")


def _candidate_topic_coverage_ok(text: str, query: str, keywords: list[str] | None = None) -> bool:
    folded_text = _fold_text(text or "")
    folded_text_ascii = folded_text.replace("đ", "d")
    tokens = []
    for raw in (keywords or _normalize_interest_keywords(query) or [query]):
        for token in _strong_topic_tokens(raw):
            folded = _fold_text(token)
            if len(folded) >= 3 and folded not in tokens:
                tokens.append(folded)
        for token in re.findall(r"[\wÀ-ỹĐđ]+", raw or ""):
            folded = _fold_text(token)
            if len(folded) >= 3 and folded not in tokens:
                tokens.append(folded)
    if len(tokens) <= 1:
        return True
    phrase_hits = 0
    for phrase in _expand_topic_phrases(query):
        folded_phrase = _fold_text(phrase)
        if len(folded_phrase) >= 5 and (folded_phrase in folded_text or folded_phrase.replace("đ", "d") in folded_text_ascii):
            phrase_hits += 1
    token_hits = sum(1 for token in tokens if token in folded_text or token.replace("đ", "d") in folded_text_ascii)
    if _monitoring_topic_implies_cyber(query):
        return phrase_hits > 0 or token_hits >= 1
    return phrase_hits > 0 or token_hits >= min(2, len(tokens))


def _fetch_trending_candidates_from_google_news(query: str, limit: int = 5) -> list[dict]:
    encoded = urllib.parse.quote(query)
    rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=vi&gl=VN&ceid=VN:vi"
    feed = _parse_feed_with_timeout(rss_url)
    candidates: list[dict] = []
    for entry in feed.entries[:limit]:
        link = (entry.get("link") or "").strip()
        if not (link and link.startswith(("http://", "https://"))):
            continue
        host = _host_from_url(link)
        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.7)
        recency = _recency_score(entry.get("published_parsed"))
        match = _keyword_match_score(entry.get("title", ""), query)
        score = round((authority * 0.35) + (recency * 0.4) + (match * 0.25), 4)
        candidates.append(
            {
                "url": link,
                "title": (entry.get("title") or "").strip(),
                "host": host,
                "query": query,
                "score": score,
            }
        )
    return candidates


def _extract_google_entry_source_host(entry: dict) -> str:
    try:
        source = entry.get("source") or {}
        source_url = (source.get("href") or source.get("url") or "").strip()
        if source_url:
            return _host_from_url(source_url)
    except Exception:
        pass
    return ""


def _fetch_google_news_fresh_candidates(query: str, limit: int = 15) -> list[dict]:
    """
    Lấy bài đang nóng theo thời gian gần (24h) từ Google News.
    Ưu tiên bài mới và khớp chủ đề để phục vụ chế độ crawl trending tự động.
    """
    encoded = urllib.parse.quote(query)
    rss_url = (
        "https://news.google.com/rss/search"
        f"?q={encoded}+when:1d&hl=vi&gl=VN&ceid=VN:vi"
    )
    feed = _parse_feed_with_timeout(rss_url)
    candidates: list[dict] = []
    for entry in feed.entries[: max(10, limit * 2)]:
        link = (entry.get("link") or "").strip()
        if not (link and link.startswith(("http://", "https://"))):
            continue
        source_host = _extract_google_entry_source_host(entry)
        host = source_host or _host_from_url(link)
        if not _is_news_host_allowed(host):
            continue
        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.75)
        recency = _recency_score(entry.get("published_parsed"))
        match = _keyword_match_score(entry.get("title", ""), query)
        score = round((authority * 0.3) + (recency * 0.45) + (match * 0.25), 4)
        candidates.append(
            {
                "url": link,
                "title": (entry.get("title") or "").strip(),
                "host": host,
                "source_host": source_host,
                "query": query,
                "score": score + 0.05,  # small boost for fresh feed
            }
        )
    # Dedup by url
    out: list[dict] = []
    seen: set[str] = set()
    for c in sorted(candidates, key=lambda x: x.get("score", 0), reverse=True):
        u = c["url"]
        if u in seen:
            continue
        seen.add(u)
        out.append(c)
        if len(out) >= limit:
            break
    return out


def _resolve_google_news_candidate_url(
    *,
    google_url: str,
    title: str,
    source_host: str,
) -> str:
    """
    Cố gắng resolve link wrapper của Google News về link bài gốc.
    Nếu redirect trực tiếp thất bại, fallback bằng truy vấn title + site:domain.
    """
    resolved = _resolve_candidate_url(google_url)
    resolved_host = _host_from_url(resolved)
    if resolved and resolved_host and resolved_host not in SEARCH_ENGINE_HOSTS:
        return resolved

    if source_host:
        query = f"{title} site:{source_host}"
        candidates: list[dict] = []
        candidates.extend(_fetch_web_candidates_from_bing_html(query, limit=4))
        candidates.extend(_fetch_web_candidates_from_duckduckgo(query, limit=4))
        for c in candidates:
            url = (c.get("url") or "").strip()
            host = _host_from_url(url)
            if not url or not host:
                continue
            if source_host not in host:
                continue
            if not _is_crawlable_candidate(url):
                continue
            return url

    return resolved if resolved else google_url


def _select_google_news_top_urls(
    *,
    topic_query: str,
    news_hosts: list[str] | None,
    top_n: int = 10,
) -> tuple[list[dict], list[str]]:
    """
    Lấy trực tiếp top kết quả Google News theo chủ đề người dùng nhập.
    Trả về candidate metadata + danh sách URL đã resolve để crawl.
    """
    merged_candidates: list[dict] = []
    merged_candidates.extend(_fetch_google_news_fresh_candidates(topic_query, limit=max(15, top_n * 2)))
    merged_candidates.extend(_fetch_trending_candidates_from_google_news(topic_query, limit=max(10, top_n)))

    # Dedup theo URL gốc trước
    seen_raw: set[str] = set()
    normalized_candidates: list[dict] = []
    for c in merged_candidates:
        raw = (c.get("url") or "").strip()
        if not raw or raw in seen_raw:
            continue
        seen_raw.add(raw)
        normalized_candidates.append(c)

    # Ưu tiên score cao, chọn đúng top_n URL đầu
    selected_urls: list[str] = []
    seen_resolved: set[str] = set()
    for c in sorted(normalized_candidates, key=lambda x: float(x.get("score", 0.0)), reverse=True):
        raw_url = (c.get("url") or "").strip()
        source_host = (c.get("source_host") or c.get("host") or "").strip().lower()
        resolved = _resolve_google_news_candidate_url(
            google_url=raw_url,
            title=(c.get("title") or "").strip(),
            source_host=source_host,
        )
        if not resolved:
            continue
        if not _is_crawlable_candidate(resolved):
            continue
        if news_hosts and not _is_url_allowed_for_news_hosts(resolved, news_hosts):
            continue
        if not _is_news_host_allowed(_host_from_url(resolved)):
            continue
        if resolved in seen_resolved:
            continue
        seen_resolved.add(resolved)
        selected_urls.append(resolved)
        if len(selected_urls) >= top_n:
            break

    # Fallback cuối: nếu vẫn chưa đủ thì dùng raw URL đã lọc host nguồn để tránh trả rỗng.
    if len(selected_urls) < top_n:
        for c in sorted(normalized_candidates, key=lambda x: float(x.get("score", 0.0)), reverse=True):
            raw_url = (c.get("url") or "").strip()
            source_host = (c.get("source_host") or c.get("host") or "").strip().lower()
            if not raw_url:
                continue
            if source_host and not _is_news_host_allowed(source_host):
                continue
            if raw_url in seen_resolved:
                continue
            if news_hosts and source_host and source_host not in set(_normalize_news_sources(news_hosts)):
                continue
            seen_resolved.add(raw_url)
            selected_urls.append(raw_url)
            if len(selected_urls) >= top_n:
                break

    return normalized_candidates, selected_urls


def _select_rss_news_top_urls(
    *,
    topic_query: str,
    news_hosts: list[str] | None,
    news_scope: str = "auto",
    top_n: int = 5,
) -> tuple[list[dict], list[str]]:
    """
    Stable mode (non-Google): tìm bài từ công cụ tìm kiếm/news search, không dùng feed RSS trực tiếp.
    """
    query_variants = _build_news_query_variants(topic_query) or [topic_query]
    preferred_hosts = _normalize_news_sources(news_hosts) if news_hosts else None

    merged_candidates: list[dict] = []
    started = time.monotonic()
    budget_seconds = 14 if preferred_hosts else 28

    def has_budget() -> bool:
        return (time.monotonic() - started) < budget_seconds

    # Nhiều biến thể query (kể cả khi chỉ 1 báo) để khớp nội dung người dùng nhập tốt hơn.
    for q in query_variants[:3]:
        if not has_budget():
            break
        merged_candidates.extend(
            _fetch_vn_news_rss_candidates(
                q,
                hosts=preferred_hosts,
                news_scope=news_scope,
                limit=max(12, top_n * 3),
            )
        )
    rss_candidates = list(merged_candidates)
    if not preferred_hosts and len(rss_candidates) < max(10, top_n * 2) and has_budget():
        # Chủ đề hẹp như Muay Thái, EPL... thường cần fallback nguồn quốc tế/web.
        for q in query_variants[:2 if preferred_hosts else 4]:
            if not has_budget():
                break
            merged_candidates.extend(_fetch_news_candidates_from_bing_news_rss(q, limit=max(8, top_n * 2)))
            if has_budget():
                merged_candidates.extend(_fetch_web_candidates_from_bing_html(f"{q} latest news", limit=max(6, top_n * 2)))
            if has_budget():
                merged_candidates.extend(_fetch_web_candidates_from_duckduckgo(f"{q} latest news", limit=max(6, top_n * 2)))
        if _normalize_news_scope(news_scope) == "global" and has_budget():
            for q in query_variants[:4]:
                for host in ("bbc.com", "nypost.com", "reuters.com", "espn.com", "skysports.com"):
                    if not has_budget():
                        break
                    merged_candidates.extend(_fetch_web_candidates_from_bing_html(f"{q} site:{host}", limit=max(3, top_n)))
                    if has_budget():
                        merged_candidates.extend(_fetch_web_candidates_from_duckduckgo(f"{q} site:{host}", limit=max(3, top_n)))
                if not has_budget():
                    break

    normalized_keywords = _normalize_interest_keywords(topic_query) or [topic_query]
    query_lang = _detect_query_language(topic_query)
    relaxed_mode = (_normalize_news_scope(news_scope) == "global") or (query_lang == "en")
    cyber = _monitoring_topic_implies_cyber(topic_query)
    min_relevance = 0.16 if cyber else (0.18 if relaxed_mode else 0.28)
    rescored_candidates: list[dict] = []
    reject_reasons: dict[str, int] = {}

    def _bump(reason: str) -> None:
        reject_reasons[reason] = int(reject_reasons.get(reason, 0)) + 1

    for c in merged_candidates:
        url = (c.get("url") or "").strip()
        host = _host_from_url(url)
        if not url or not host:
            _bump("invalid_url_or_host")
            continue
        if not _is_news_host_allowed(host):
            _bump("host_not_allowed")
            continue
        if news_hosts and not _is_url_allowed_for_news_hosts(url, news_hosts):
            _bump("host_not_in_selected_news_sources")
            continue
        text = f"{(c.get('title') or '').strip()} {(c.get('summary') or '').strip()} {url}"
        if _exclude_news_candidate_for_topic(topic_query, text):
            _bump("excluded_by_topic_rule")
            continue
        if not _candidate_topic_coverage_ok(text, topic_query, normalized_keywords):
            _bump("topic_coverage_fail")
            continue
        relevance = _topic_relevance_score(text, topic_query, normalized_keywords)
        if relevance < min_relevance:
            _bump("relevance_below_min")
            continue
        base_score = float(c.get("score", 0.0))
        row = dict(c)
        comment_bonus = _comment_host_priority_bonus(host)
        row["score"] = round((base_score * 0.55) + (relevance * 0.45) + comment_bonus, 4)
        row["relevance"] = round(relevance, 4)
        row["comment_host_bonus"] = comment_bonus
        rescored_candidates.append(row)

    # dedup keep best score
    best_by_url: dict[str, dict] = {}
    for c in rescored_candidates:
        url = (c.get("url") or "").strip()
        if not url:
            continue
        prev = best_by_url.get(url)
        if not prev or float(c.get("score", 0.0)) > float(prev.get("score", 0.0)):
            best_by_url[url] = c

    sorted_candidates = sorted(best_by_url.values(), key=lambda x: float(x.get("score", 0.0)), reverse=True)
    if not sorted_candidates:
        # Fallback an toàn: giữ lại URL crawlable khi relevance quá thấp nhưng user vẫn cần có kết quả.
        seen_fallback: set[str] = set()
        for c in merged_candidates:
            url = (c.get("url") or "").strip()
            host = _host_from_url(url)
            if not url or url in seen_fallback:
                continue
            if not _is_crawlable_candidate(url):
                continue
            if not _is_news_host_allowed(host):
                continue
            if news_hosts and not _is_url_allowed_for_news_hosts(url, news_hosts):
                continue
            fb_text = f"{(c.get('title') or '').strip()} {(c.get('summary') or '').strip()} {url}"
            if _exclude_news_candidate_for_topic(topic_query, fb_text):
                continue
            seen_fallback.add(url)
            sorted_candidates.append({
                **c,
                "score": float(c.get("score", 0.0)),
                "relevance": 0.0,
            })
            if len(sorted_candidates) >= max(top_n * 3, 12):
                break
    selected_urls: list[str] = []
    seen: set[str] = set()
    host_count: dict[str, int] = {}
    normalized_hosts = _normalize_news_sources(news_hosts) if news_hosts else []
    # Chỉ 1 domain báo (vd. tuoitre.vn): không giới hạn "đa host" — lấy đủ top_n bài liên quan.
    single_news_outlet = bool(normalized_hosts and len(normalized_hosts) == 1)
    if single_news_outlet:
        target_unique_hosts = top_n
        per_host_cap = top_n
    else:
        target_unique_hosts = min(max(2, top_n), len(normalized_hosts) if normalized_hosts else 3)
        per_host_cap = 1

    # Pass 1: đa nguồn (mỗi host tối đa 1 bài) hoặc nhiều bài cùng báo khi chỉ chọn 1 outlet
    for c in sorted_candidates:
        url = (c.get("url") or "").strip()
        if not url or url in seen:
            _bump("selected_pass1_seen_or_empty")
            continue
        if not _is_crawlable_candidate(url):
            _bump("selected_pass1_not_crawlable")
            continue
        if news_hosts and not _is_url_allowed_for_news_hosts(url, news_hosts):
            _bump("selected_pass1_host_not_allowed")
            continue
        final_text = f"{c.get('title') or ''} {url}"
        if _exclude_news_candidate_for_topic(topic_query, final_text):
            _bump("selected_pass1_excluded_by_topic_rule")
            continue
        if not _candidate_topic_coverage_ok(final_text, topic_query, normalized_keywords):
            _bump("selected_pass1_coverage_fail")
            continue
        host = _host_from_url(url)
        if not host:
            _bump("selected_pass1_missing_host")
            continue
        if host_count.get(host, 0) >= per_host_cap:
            _bump("selected_pass1_per_host_cap")
            continue
        seen.add(url)
        selected_urls.append(url)
        host_count[host] = host_count.get(host, 0) + 1
        if len(selected_urls) >= top_n or len(host_count) >= target_unique_hosts:
            break

    # Pass 2: fill thêm theo score; giới hạn 2 bài/host khi nhiều báo, hoặc đầy top_n khi 1 báo
    per_host_cap = top_n if single_news_outlet else max(3, min(10, max(2, top_n // 3)))
    for c in sorted_candidates:
        if len(selected_urls) >= top_n:
            break
        url = (c.get("url") or "").strip()
        if not url or url in seen:
            _bump("selected_pass2_seen_or_empty")
            continue
        if not _is_crawlable_candidate(url):
            _bump("selected_pass2_not_crawlable")
            continue
        if news_hosts and not _is_url_allowed_for_news_hosts(url, news_hosts):
            _bump("selected_pass2_host_not_allowed")
            continue
        final_text = f"{c.get('title') or ''} {url}"
        if _exclude_news_candidate_for_topic(topic_query, final_text):
            _bump("selected_pass2_excluded_by_topic_rule")
            continue
        if not _candidate_topic_coverage_ok(final_text, topic_query, normalized_keywords):
            _bump("selected_pass2_coverage_fail")
            continue
        host = _host_from_url(url)
        if not host:
            _bump("selected_pass2_missing_host")
            continue
        if host_count.get(host, 0) >= per_host_cap:
            _bump("selected_pass2_per_host_cap")
            continue
        seen.add(url)
        selected_urls.append(url)
        host_count[host] = host_count.get(host, 0) + 1
        if len(selected_urls) >= top_n:
            break
    logger.debug(
        "[RSS-SELECT] topic=%r merged=%s rescored=%s selected=%s reject_reasons=%s",
        topic_query[:120],
        len(merged_candidates),
        len(sorted_candidates),
        len(selected_urls),
        reject_reasons,
    )
    return sorted_candidates, selected_urls


def _fetch_news_candidates_from_bing_news_rss(query: str, limit: int = 5) -> list[dict]:
    encoded = urllib.parse.quote(query)
    rss_url = f"https://www.bing.com/news/search?q={encoded}&format=rss&mkt=vi-vn"
    feed = _parse_feed_with_timeout(rss_url)
    candidates: list[dict] = []
    for entry in feed.entries[:limit]:
        link = _decode_bing_apiclick_url((entry.get("link") or "").strip())
        if not (link and link.startswith(("http://", "https://"))):
            continue
        host = _host_from_url(link)
        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.72)
        recency = _recency_score(entry.get("published_parsed"))
        match = _keyword_match_score(entry.get("title", ""), query)
        score = round((authority * 0.4) + (recency * 0.35) + (match * 0.25), 4)
        candidates.append(
            {
                "url": link,
                "title": (entry.get("title") or "").strip(),
                "host": host,
                "query": query,
                "score": score,
            }
        )
    return candidates


def _fetch_direct_news_feed_candidates(query: str, hosts: list[str] | None, limit: int = 12) -> list[dict]:
    normalized_hosts = _normalize_news_sources(hosts) if hosts else list(VN_NEWS_RSS_FEEDS.keys())
    query_keywords = _normalize_interest_keywords(query) or [query]
    out: list[dict] = []
    seen: set[str] = set()
    started = time.monotonic()
    for host in normalized_hosts[:6]:
        # Không cắt 3 feed đầu: với Tuổi Trẻ, bài kinh tế/năng lượng thường ở feed thứ 4 (kinh-doanh).
        feeds = VN_NEWS_RSS_FEEDS.get(host, [])
        for feed_url in feeds:
            if time.monotonic() - started > 12:
                return out
            feed = _parse_feed_with_timeout(feed_url, timeout=3)
            for entry in feed.entries[:20]:
                link = (entry.get("link") or "").strip()
                if not link or link in seen or not link.startswith(("http://", "https://")):
                    continue
                entry_host = _host_from_url(link)
                if hosts and not _is_url_allowed_for_news_hosts(link, hosts):
                    continue
                title = (entry.get("title") or "").strip()
                summary_text = strip_html(entry.get("summary") or entry.get("description") or "")
                text = f"{title} {summary_text} {link}"
                if _exclude_news_candidate_for_topic(query, text):
                    continue
                if not _candidate_topic_coverage_ok(text, query, query_keywords):
                    continue
                relevance = _topic_relevance_score(text, query, query_keywords)
                match = _keyword_match_score(title, query)
                if relevance < 0.24 and match < 0.28:
                    continue
                seen.add(link)
                authority = SOURCE_AUTHORITY_SCORE.get(entry_host, 0.75)
                recency = _recency_score(entry.get("published_parsed"))
                out.append({
                    "url": link,
                    "title": title or entry_host,
                    "summary": summary_text[:400],
                    "host": entry_host,
                    "query": query,
                    "score": round((authority * 0.25) + (recency * 0.3) + (relevance * 0.3) + (match * 0.15), 4),
                })
                if len(out) >= limit:
                    return sorted(out, key=lambda x: x.get("score", 0), reverse=True)
    return sorted(out, key=lambda x: x.get("score", 0), reverse=True)


def _fetch_vn_news_rss_candidates(
    query: str,
    hosts: list[str] | None = None,
    news_scope: str = "auto",
    limit: int = 8,
) -> list[dict]:
    """
    Discover bài báo bằng news/web search (không dùng RSS trực tiếp từ toà soạn).
    Giữ tên hàm để tương thích call-site cũ.
    """
    query_lang = _detect_query_language(query)
    normalized_scope = _normalize_news_scope(news_scope)
    query_variants = _build_news_query_variants(query) or [query]
    preferred_hosts: list[str]
    if hosts:
        preferred_hosts = hosts
    else:
        if normalized_scope == "global":
            preferred_hosts = list(GLOBAL_NEWS_RSS_FEEDS.keys()) + list(VN_NEWS_RSS_FEEDS.keys())
        elif normalized_scope == "vn":
            preferred_hosts = list(VN_NEWS_RSS_FEEDS.keys()) + list(GLOBAL_NEWS_RSS_FEEDS.keys())
        elif query_lang == "en":
            preferred_hosts = list(GLOBAL_NEWS_RSS_FEEDS.keys()) + list(VN_NEWS_RSS_FEEDS.keys())
        else:
            preferred_hosts = list(VN_NEWS_RSS_FEEDS.keys()) + list(GLOBAL_NEWS_RSS_FEEDS.keys())

    candidates: list[dict] = []
    started = time.monotonic()
    # Khi chỉ định host (vd. tuoitre): cần thời gian + nhiều biến thể query để đủ bài sát chủ đề.
    budget_seconds = 18 if hosts else 18
    max_variants = 5 if _monitoring_topic_implies_gold_market(query) else (3 if hosts else 3)

    def has_budget() -> bool:
        return (time.monotonic() - started) < budget_seconds

    candidates.extend(_fetch_direct_news_feed_candidates(query, hosts=preferred_hosts, limit=max(8, min(24, limit))))

    # Query chung
    for q in query_variants[:max_variants]:
        if not has_budget():
            break
        candidates.extend(_fetch_news_candidates_from_bing_news_rss(q, limit=max(8, min(24, limit * 2))))
        if not has_budget():
            break
        candidates.extend(_fetch_web_candidates_from_bing_html(f"{q} latest news", limit=max(6, min(18, limit * 2))))
        if has_budget():
            candidates.extend(_fetch_web_candidates_from_duckduckgo(f"{q} latest news", limit=max(6, min(18, limit * 2))))
        if query_lang != "en":
            if has_budget():
                candidates.extend(_fetch_web_candidates_from_bing_html(f"{q} tin moi", limit=max(4, min(12, limit))))
            if has_budget():
                candidates.extend(_fetch_web_candidates_from_duckduckgo(f"{q} tin moi", limit=max(4, min(12, limit))))

    # Query theo host lớn để tăng độ phủ và chất lượng
    host_probe = preferred_hosts[:6]
    for q in query_variants[:2 if hosts else 2]:
        for host in host_probe:
            if not has_budget():
                break
            candidates.extend(_fetch_web_candidates_from_bing_html(f"{q} site:{host}", limit=max(2, min(5, limit // 2 + 1))))
            if has_budget():
                candidates.extend(_fetch_web_candidates_from_duckduckgo(f"{q} site:{host}", limit=max(2, min(5, limit // 2 + 1))))
        if not has_budget():
            break

    normalized_keywords = _normalize_interest_keywords(query) or [query]
    # Thu hẹp 1 báo: title RSS/ Bing ngắn — hạ ngưỡng một chút để vẫn lọc được bài đúng chủ đề.
    _narrow_hosts = bool(hosts)
    if query_lang in {"en", "mixed"}:
        match_gate = 0.38
        relevance_gate = 0.42
    elif _narrow_hosts:
        match_gate = 0.4
        relevance_gate = 0.38
    else:
        match_gate = 0.46
        relevance_gate = 0.5

    filtered_candidates: list[dict] = []
    for entry in candidates:
        link = (entry.get("url") or "").strip()
        if not link or not link.startswith(("http://", "https://")):
            continue
        low = link.lower()
        if any(x in low for x in ["/tag/", "/tags/", "/search", "/tim-kiem", "/video/", "/podcast/"]):
            continue
        entry_host = _host_from_url(link)
        if not _is_news_host_allowed(entry_host):
            continue
        if hosts and not _is_url_allowed_for_news_hosts(link, hosts):
            continue
        title = (entry.get("title") or "").strip()
        summary_text = (entry.get("summary") or "").strip()[:400]
        candidate_text = f"{title} {summary_text} {link}".strip()
        if _exclude_news_candidate_for_topic(query, candidate_text):
            continue
        match = _keyword_match_score(title, query)
        relevance = _topic_relevance_score(candidate_text, query, normalized_keywords)
        if match < match_gate and relevance < relevance_gate:
            folded_summary = _fold_text(summary_text.lower())
            strong_tokens = [_fold_text(tok) for tok in _strong_topic_tokens(query) if len(tok) >= 3]
            if not any(tok and tok in folded_summary for tok in strong_tokens):
                continue
        authority = SOURCE_AUTHORITY_SCORE.get(entry_host, 0.8)
        base_score = float(entry.get("score", 0.0))
        score = round((authority * 0.2) + (base_score * 0.35) + (match * 0.2) + (relevance * 0.25), 4)
        filtered_candidates.append({
            "url": link,
            "title": title or entry_host,
            "summary": summary_text,
            "host": entry_host,
            "query": query,
            "score": score,
        })

    filtered_candidates.sort(key=lambda x: x.get("score", 0), reverse=True)
    seen: set[str] = set()
    out: list[dict] = []
    for c in filtered_candidates:
        url = c["url"]
        if url not in seen:
            seen.add(url)
            out.append(c)
        if len(out) >= limit:
            break
    return out


def _fetch_tuoitre_news_candidates(query: str, limit: int = 6) -> list[dict]:
    scoped_query = f"{query} site:tuoitre.vn"
    merged: list[dict] = []
    merged.extend(_fetch_vn_news_rss_candidates(query, hosts=["tuoitre.vn"], limit=limit))
    merged.extend(_fetch_news_candidates_from_bing_news_rss(scoped_query, limit=limit))
    merged.extend(_fetch_web_candidates_from_bing_html(scoped_query, limit=max(3, limit // 2)))
    merged.extend(_fetch_web_candidates_from_duckduckgo(scoped_query, limit=max(3, limit // 2)))

    out: list[dict] = []
    seen = set()
    for c in merged:
        url = (c.get("url") or "").strip()
        if not url or url in seen:
            continue
        host = _host_from_url(url)
        if not _is_news_host_allowed(host):
            continue
        seen.add(url)
        out.append(c)
        if len(out) >= limit:
            break
    return out


def _fetch_platform_candidates_from_bing(query: str, platform: str, limit: int = 5) -> list[dict]:
    encoded = urllib.parse.quote(query)
    rss_url = f"https://www.bing.com/search?q={encoded}&format=rss&setlang=vi"
    feed = _parse_feed_with_timeout(rss_url)
    candidates: list[dict] = []
    for entry in feed.entries[:limit]:
        link = (entry.get("link") or "").strip()
        if not (link and link.startswith(("http://", "https://"))):
            continue

        host = _host_from_url(link)
        title = (entry.get("title") or "").strip()
        lower_link = link.lower()

        if platform == "facebook":
            if "facebook.com" not in host and "fb.com" not in host:
                continue
        elif platform == "youtube":
            if "youtube.com" not in host and "youtu.be" not in host:
                continue
        elif platform == "tiktok":
            if "tiktok.com" not in host:
                continue

        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.7)
        recency = _recency_score(entry.get("published_parsed"))
        match = _keyword_match_score(title, query)
        score = (authority * 0.35) + (recency * 0.35) + (match * 0.3)

        # Platform-specific boost for likely post/video URLs
        if platform == "facebook" and any(part in lower_link for part in ["/posts/", "/videos/", "permalink", "story.php"]):
            score += 0.2
        if platform == "youtube" and any(part in lower_link for part in ["/watch", "/shorts/"]):
            score += 0.15
        if platform == "tiktok" and "/video/" in lower_link:
            score += 0.15

        candidates.append(
            {
                "url": link,
                "title": title,
                "host": host,
                "query": query,
                "score": round(score, 4),
            }
        )
    return candidates


def _fetch_platform_candidates_from_bing_html(query: str, platform: str, limit: int = 5) -> list[dict]:
    try:
        response = requests.get(
            "https://www.bing.com/search",
            params={"q": query, "setlang": "vi"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        response.raise_for_status()
    except Exception:
        return []

    html = response.text or ""
    # Ưu tiên lấy href ở block kết quả chuẩn của Bing
    normalized_html = html.replace("\\u002f", "/").replace("\\/", "/")
    algo_links = re.findall(r'<li class="b_algo".*?<a href="(https?://[^"]+)"', normalized_html, flags=re.IGNORECASE | re.DOTALL)
    fallback_links = re.findall(r'href="(https?://[^"]+)"', normalized_html, flags=re.IGNORECASE)
    domain_links = re.findall(r'https?://(?:www\.)?(?:m\.)?(?:facebook\.com|fb\.com|youtube\.com|youtu\.be|tiktok\.com)/[^\s"\'<>]+', normalized_html, flags=re.IGNORECASE)
    raw_links = algo_links + fallback_links + domain_links

    candidates: list[dict] = []
    seen: set[str] = set()
    for raw in raw_links:
        link = _decode_bing_redirect_url(unescape(raw.strip()))
        if not link or link in seen:
            continue
        seen.add(link)

        host = _host_from_url(link)
        lower_link = link.lower()
        title = host

        if platform == "facebook":
            if "facebook.com" not in host and "fb.com" not in host:
                continue
            # Bỏ link profile/home/login khó crawl được nội dung
            if any(part in lower_link for part in ["/login", "/recover", "/help", "/sharer.php"]):
                continue
        elif platform == "youtube":
            if "youtube.com" not in host and "youtu.be" not in host:
                continue
        elif platform == "tiktok":
            if "tiktok.com" not in host:
                continue

        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.7)
        match = _keyword_match_score(lower_link, query)
        score = (authority * 0.5) + (match * 0.5)

        if platform == "facebook" and any(part in lower_link for part in ["/posts/", "/videos/", "permalink", "story.php"]):
            score += 0.25
        if platform == "youtube" and any(part in lower_link for part in ["/watch", "/shorts/"]):
            score += 0.15
        if platform == "tiktok" and "/video/" in lower_link:
            score += 0.15

        candidates.append(
            {
                "url": link,
                "title": title,
                "host": host,
                "query": query,
                "score": round(score, 4),
            }
        )
        if len(candidates) >= limit:
            break

    return candidates


def _fetch_platform_candidates_from_duckduckgo_html(query: str, platform: str, limit: int = 5) -> list[dict]:
    try:
        response = requests.get(
            "https://duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        response.raise_for_status()
    except Exception:
        return []

    html = response.text or ""
    encoded_links = re.findall(r"uddg=([^&\"'>]+)", html, flags=re.IGNORECASE)

    candidates: list[dict] = []
    seen: set[str] = set()
    for encoded in encoded_links:
        link = urllib.parse.unquote(unescape(encoded.strip()))
        if not link or not link.startswith(("http://", "https://")):
            continue
        if link in seen:
            continue
        seen.add(link)

        host = _host_from_url(link)
        lower_link = link.lower()
        title = host

        if platform == "facebook":
            if "facebook.com" not in host and "fb.com" not in host:
                continue
            if any(part in lower_link for part in ["/login", "/recover", "/help", "/sharer.php"]):
                continue
        elif platform == "youtube":
            if "youtube.com" not in host and "youtu.be" not in host:
                continue
        elif platform == "tiktok":
            if "tiktok.com" not in host:
                continue

        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.7)
        match = _keyword_match_score(lower_link, query)
        score = (authority * 0.5) + (match * 0.5)
        if platform == "facebook" and any(part in lower_link for part in ["/posts/", "/videos/", "permalink", "story.php"]):
            score += 0.25

        candidates.append(
            {
                "url": link,
                "title": title,
                "host": host,
                "query": query,
                "score": round(score, 4),
            }
        )
        if len(candidates) >= limit:
            break
    return candidates


def _fetch_web_candidates_from_duckduckgo(query: str, limit: int = 6) -> list[dict]:
    """
    Generic web candidates with real destination URLs (non-wrapper).
    Useful to avoid only getting news.google.com redirect URLs.
    """
    try:
        response = requests.get(
            "https://duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        response.raise_for_status()
    except Exception:
        return []

    html = response.text or ""
    encoded_links = re.findall(r"uddg=([^&\"'>]+)", html, flags=re.IGNORECASE)
    candidates: list[dict] = []
    seen: set[str] = set()
    for encoded in encoded_links:
        link = urllib.parse.unquote(unescape(encoded.strip()))
        if not link.startswith(("http://", "https://")):
            continue
        if link in seen:
            continue
        seen.add(link)
        host = _host_from_url(link)
        lower_link = link.lower()
        # Skip noisy/share pages
        if any(part in lower_link for part in ["/login", "/privacy", "/terms", "/tag/", "/search?"]):
            continue
        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.65)
        match = _keyword_match_score(lower_link, query)
        score = round((authority * 0.55) + (match * 0.45), 4)
        candidates.append(
            {
                "url": link,
                "title": host,
                "host": host,
                "query": query,
                "score": score,
            }
        )
        if len(candidates) >= limit:
            break
    return candidates


def _fetch_web_candidates_from_bing_html(query: str, limit: int = 6) -> list[dict]:
    try:
        response = requests.get(
            "https://www.bing.com/search",
            params={"q": query, "setlang": "vi"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=12,
        )
        response.raise_for_status()
    except Exception:
        return []

    html = response.text or ""
    normalized_html = html.replace("\\u002f", "/").replace("\\/", "/")
    raw_links = re.findall(r'<li class="b_algo".*?<a href="(https?://[^"]+)"', normalized_html, flags=re.IGNORECASE | re.DOTALL)

    candidates: list[dict] = []
    seen: set[str] = set()
    for raw in raw_links:
        link = _decode_bing_redirect_url(unescape(raw.strip()))
        if not link.startswith(("http://", "https://")):
            continue
        if link in seen:
            continue
        seen.add(link)
        host = _host_from_url(link)
        if host in SEARCH_ENGINE_HOSTS:
            continue
        if not _is_crawlable_candidate(link):
            continue
        match = _keyword_match_score(link.lower(), query)
        authority = SOURCE_AUTHORITY_SCORE.get(host, 0.65)
        score = round((authority * 0.55) + (match * 0.45), 4)
        candidates.append(
            {
                "url": link,
                "title": host,
                "host": host,
                "query": query,
                "score": score,
            }
        )
        if len(candidates) >= limit:
            break
    return candidates


def _collect_platform_candidates(
    keywords: list[str],
    platforms: list[str],
    limit_per_query: int = 4,
    topic_query: str = "",
    news_hosts: list[str] | None = None,
    news_scope: str = "auto",
) -> list[dict]:
    candidates: list[dict] = []
    # Keep query count bounded for responsiveness
    seed_keywords = keywords[:3]
    for keyword in seed_keywords:
        if "news" in platforms:
            rss_hosts = _normalize_news_sources(news_hosts) if news_hosts else None
            candidates.extend(
                _fetch_vn_news_rss_candidates(
                    keyword,
                    hosts=rss_hosts,
                    news_scope=news_scope,
                    limit=max(20, limit_per_query * 8),
                )
            )
        if "facebook" in platforms:
            candidates.extend(_fetch_platform_candidates_from_bing(f"{keyword} site:facebook.com", "facebook", limit=limit_per_query))
            candidates.extend(_fetch_platform_candidates_from_bing_html(f"{keyword} site:facebook.com", "facebook", limit=max(2, limit_per_query // 2)))
            candidates.extend(_fetch_platform_candidates_from_duckduckgo_html(f"{keyword} site:facebook.com", "facebook", limit=max(2, limit_per_query)))
            # Ưu tiên URL dạng bài viết/video vì crawl gần với manual URL hơn
            candidates.extend(_fetch_platform_candidates_from_duckduckgo_html(f"{keyword} site:facebook.com/posts", "facebook", limit=max(2, limit_per_query)))
            candidates.extend(_fetch_platform_candidates_from_duckduckgo_html(f"{keyword} site:facebook.com/videos", "facebook", limit=max(2, limit_per_query // 2)))
        if "youtube" in platforms:
            if _youtube_api_available():
                try:
                    from backend.services.youtube_service import search_videos
                    yt_results = search_videos(keyword, max_results=max(3, limit_per_query))
                    for v in yt_results:
                        candidates.append({
                            "url": v["url"],
                            "title": v.get("title", ""),
                            "host": "youtube.com",
                            "query": keyword,
                            "score": 0.9,
                        })
                except Exception:
                    pass
            else:
                candidates.extend(_fetch_platform_candidates_from_bing(f"{keyword} site:youtube.com", "youtube", limit=limit_per_query))
                candidates.extend(_fetch_platform_candidates_from_bing_html(f"{keyword} site:youtube.com", "youtube", limit=max(2, limit_per_query // 2)))
                candidates.extend(_fetch_platform_candidates_from_duckduckgo_html(f"{keyword} site:youtube.com", "youtube", limit=max(2, limit_per_query)))
        if "tiktok" in platforms:
            candidates.extend(_fetch_platform_candidates_from_bing(f"{keyword} site:tiktok.com", "tiktok", limit=limit_per_query))
            candidates.extend(_fetch_platform_candidates_from_bing_html(f"{keyword} site:tiktok.com", "tiktok", limit=max(2, limit_per_query // 2)))
            candidates.extend(_fetch_platform_candidates_from_duckduckgo_html(f"{keyword} site:tiktok.com", "tiktok", limit=max(2, limit_per_query)))
    pset_plat = {(p or "").strip().lower() for p in (platforms or []) if p}
    rescored: list[dict] = []
    for candidate in candidates:
        cand_url = (candidate.get("url") or "").strip()
        low_cu = cand_url.lower()
        if "facebook" not in pset_plat and (
            "facebook.com" in low_cu or "fb.com" in low_cu or "mbasic.facebook.com" in low_cu
        ):
            continue
        hay = f"{candidate.get('title', '')} {candidate.get('url', '')}"
        relevance = _topic_relevance_score(hay, topic_query or (keywords[0] if keywords else ""), keywords)
        if relevance < 0.2:
            continue
        if "news" in platforms:
            url = (candidate.get("url") or "").strip()
            if url and not _is_url_allowed_for_news_hosts(url, news_hosts):
                continue
        merged_score = (float(candidate.get("score", 0.0)) * 0.55) + (relevance * 0.45)
        host = _host_from_url(candidate.get("url", ""))
        if host == "news.google.com":
            merged_score *= 0.65
        row = dict(candidate)
        row["relevance"] = round(relevance, 4)
        row["score"] = round(merged_score, 4)
        rescored.append(row)
    return rescored


def _select_top_trending_urls(candidates: list[dict], max_urls: int, min_score: float = 0.34) -> list[str]:
    candidates_sorted = sorted(candidates, key=lambda x: x.get("score", 0.0), reverse=True)
    seen = set()
    urls: list[str] = []
    for c in candidates_sorted:
        raw_url = c.get("url")
        url = _resolve_candidate_url(raw_url)
        if not url or url in seen:
            continue
        if not _is_crawlable_candidate(url):
            continue
        if float(c.get("score", 0.0)) < min_score:
            continue
        seen.add(url)
        urls.append(url)
        if len(urls) >= max_urls:
            break
    # Fallback: nếu lọc quá chặt thì vẫn lấy top để tránh trả rỗng
    if not urls and candidates_sorted:
        for c in candidates_sorted:
            url = _resolve_candidate_url(c.get("url"))
            if not url or url in seen:
                continue
            if not _is_crawlable_candidate(url):
                continue
            seen.add(url)
            urls.append(url)
            if len(urls) >= max_urls:
                break
    return urls


def _topic_article_keep_limit(requested: int) -> int:
    cap = max(10, min(200, int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50) or 50)))
    return max(5, min(cap, int(requested)))


def _cleanup_old_topic_articles(db: Session, topic_id: int, keep_limit: int = 50) -> tuple[int, int]:
    """
    Giữ lại tối đa `keep_limit` bài mới nhất theo topic.
    Xóa comment + article cũ để tránh phình dữ liệu và xung đột khi crawl nhiều vòng.
    """
    keep_limit = _topic_article_keep_limit(keep_limit)
    rows = db.query(NewsArticle.id).filter(
        NewsArticle.topic_id == topic_id
    ).order_by(
        NewsArticle.created_at.desc(),
        NewsArticle.id.desc(),
    ).all()
    article_ids = [r[0] for r in rows]
    if len(article_ids) <= keep_limit:
        return 0, 0
    stale_ids = article_ids[keep_limit:]
    deleted_comments = db.query(Comment).filter(Comment.news_article_id.in_(stale_ids)).delete(synchronize_session=False)
    deleted_articles = db.query(NewsArticle).filter(NewsArticle.id.in_(stale_ids)).delete(synchronize_session=False)
    db.flush()
    return int(deleted_articles or 0), int(deleted_comments or 0)


def _cleanup_expired_topic_articles(db: Session, topic_id: int, retention_days: int = 14) -> tuple[int, int]:
    """Delete old topic articles/comments by age to keep monitoring data fresh."""
    days = max(3, min(90, int(retention_days or 14)))
    cutoff = datetime.utcnow() - timedelta(days=days)
    rows = db.query(NewsArticle.id).filter(
        NewsArticle.topic_id == topic_id,
        NewsArticle.created_at < cutoff,
    ).all()
    article_ids = [r[0] for r in rows]
    if not article_ids:
        return 0, 0
    deleted_comments = db.query(Comment).filter(Comment.news_article_id.in_(article_ids)).delete(synchronize_session=False)
    deleted_articles = db.query(NewsArticle).filter(NewsArticle.id.in_(article_ids)).delete(synchronize_session=False)
    db.flush()
    return int(deleted_articles or 0), int(deleted_comments or 0)


def _purge_topic_articles(db: Session, topic_id: int) -> tuple[int, int]:
    rows = db.query(NewsArticle.id).filter(NewsArticle.topic_id == topic_id).all()
    article_ids = [r[0] for r in rows]
    if not article_ids:
        return 0, 0
    deleted_comments = db.query(Comment).filter(Comment.news_article_id.in_(article_ids)).delete(synchronize_session=False)
    deleted_articles = db.query(NewsArticle).filter(NewsArticle.id.in_(article_ids)).delete(synchronize_session=False)
    db.flush()
    return int(deleted_articles or 0), int(deleted_comments or 0)


def _run_auto_monitor_crawl(
    *,
    db: Session,
    current_user: User,
    topic_id: int,
    urls: list[str],
    source: str,
    crawl_comments: bool,
    comment_limit: int,
    target_articles: int = 4,
    max_probe_urls: int = 15,
    crawl_timeout_seconds: int = 12,
    time_budget_seconds: int = 55,
) -> tuple[list[dict], list[Comment]]:
    """
    Crawl in batches and stop only when quality target is met.
    This gives behavior closer to manual URL crawl quality.
    """
    articles: list[dict] = []
    comments: list[Comment] = []
    if not urls:
        return articles, comments

    started = time.monotonic()
    probe_urls = urls[:max(3, min(max_probe_urls, len(urls)))]
    # Lô 4 URL/giây đoạn: giảm số vòng lặp (Crawl4AI vẫn nối tiếp trong run_crawl, nhưng ít overhead gọi hàm hơn lô 3).
    batch_size = 4
    for start in range(0, len(probe_urls), batch_size):
        if time.monotonic() - started > max(20, int(time_budget_seconds)):
            break
        batch = probe_urls[start : start + batch_size]
        batch_articles, batch_comments = run_crawl(
            urls=batch,
            db=db,
            current_user=current_user,
            topic_id=topic_id,
            source=source,
            max_chars=4000,
            crawl_comments=crawl_comments,
            comment_limit=comment_limit,
            crawl_timeout=max(8, int(crawl_timeout_seconds)),
        )
        if batch_articles:
            articles.extend(batch_articles)
        if batch_comments:
            comments.extend(batch_comments)

        # Với crawl comments, cố gắng đạt cả bài + bình luận để đủ dữ liệu trend
        if crawl_comments:
            if len(articles) >= target_articles and len(comments) >= max(4, min(8, target_articles)):
                break
        else:
            if len(articles) >= target_articles:
                break
    # Dedup bài theo URL trong cùng lần crawl để tránh lặp kết quả do nhiều feed trỏ cùng bài.
    dedup_articles: list[dict] = []
    seen_article_urls: set[str] = set()
    for article in articles:
        src = (article.get("source_url") or "").split("#reputa-topic-", 1)[0].strip()
        if not src or src in seen_article_urls:
            continue
        seen_article_urls.add(src)
        dedup_articles.append(article)

    # Ưu tiên bài có nhiều bình luận trước, sau đó mới theo thứ tự nhận về.
    comment_count_by_url: dict[str, int] = {}
    for c in comments:
        cu = (getattr(c, "article_url", "") or "").split("#reputa-topic-", 1)[0].strip()
        if not cu:
            continue
        comment_count_by_url[cu] = comment_count_by_url.get(cu, 0) + 1

    dedup_articles.sort(
        key=lambda a: comment_count_by_url.get(((a.get("source_url") or "").split("#reputa-topic-", 1)[0].strip()), 0),
        reverse=True,
    )
    dedup_articles = dedup_articles[: max(5, target_articles)]

    allowed_urls = {
        (a.get("source_url") or "").split("#reputa-topic-", 1)[0].strip()
        for a in dedup_articles
    }
    filtered_comments: list[Comment] = []
    for c in comments:
        cu = (getattr(c, "article_url", "") or "").split("#reputa-topic-", 1)[0].strip()
        if cu in allowed_urls:
            filtered_comments.append(c)

    return dedup_articles, filtered_comments


def _create_crawl_run(
    db: Session,
    *,
    user_id: int,
    topic_id: int,
    trigger_type: str,
    candidates: list[dict],
    selected_urls: list[str],
) -> CrawlRun:
    run = CrawlRun(
        user_id=user_id,
        topic_id=topic_id,
        trigger_type=trigger_type,
        status="running",
        total_candidates=len(candidates),
        selected_urls_count=len(selected_urls),
        selected_urls_json=json.dumps(selected_urls, ensure_ascii=False),
    )
    db.add(run)
    db.flush()
    return run


def _finalize_crawl_run(
    db: Session,
    *,
    run: CrawlRun,
    success_count: int,
    selected_urls: list[str],
    crawled_articles: list[dict] | None = None,
    comments_count: int,
    fallback_saved_count: int = 0,
    error_message: str | None = None,
) -> None:
    success_urls = set()
    for item in (crawled_articles or []):
        url = (item.get("source_url") or "").strip()
        if url:
            success_urls.add(url)
    failed_urls = [u for u in selected_urls if u not in success_urls] if success_urls else []
    failed_count = max(0, len(selected_urls) - success_count)
    run.crawled_success_count = success_count
    run.crawled_failed_count = failed_count
    run.comments_count = comments_count
    run.fallback_saved_count = fallback_saved_count
    run.failed_urls_json = json.dumps(failed_urls, ensure_ascii=False)
    run.error_message = error_message
    run.finished_at = datetime.utcnow()
    if error_message:
        run.status = "failed"
    elif success_count == 0 and fallback_saved_count > 0:
        run.status = "partial"
    elif failed_count > 0:
        run.status = "partial"
    else:
        run.status = "success"
    db.flush()


def _fallback_ingest_from_candidates(
    *,
    db: Session,
    topic: Topic,
    source: str,
    candidates: list[dict],
    topic_query: str = "",
    keywords: list[str] | None = None,
    min_relevance: float = 0.0,
    limit: int = 5,
) -> list[dict]:
    """
    Fallback ổn định: nếu crawl nội dung thất bại, vẫn lưu bài từ metadata candidate
    để dashboard không bị 0 bài viết.
    """
    saved_rows: list[dict] = []
    count = 0
    monitor_platforms = json.loads(topic.monitor_platforms) if topic.monitor_platforms else ["news"]
    for c in candidates:
        if count >= limit:
            break
        raw_url = (c.get("url") or "").strip()
        if not raw_url:
            continue
        url = _resolve_candidate_url(raw_url)
        if not url:
            continue
        if not _is_url_allowed_for_platforms(url, monitor_platforms):
            continue
        if topic_query:
            hay = f"{(c.get('title') or '').strip()} {(c.get('summary') or '').strip()} {url}"
            if _exclude_news_candidate_for_topic(topic_query, hay):
                continue
            relevance = _topic_relevance_score(hay, topic_query, keywords or [topic.main_keyword])
            if relevance < max(0.0, min(1.0, float(min_relevance or 0.0))):
                continue
        exists = db.query(NewsArticle).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.source_url == url,
        ).first()
        if exists:
            continue
        source_url_to_store = url
        global_same_url = db.query(NewsArticle).filter(NewsArticle.source_url == url).first()
        if global_same_url and global_same_url.topic_id != topic.id:
            source_url_to_store = f"{url}#reputa-topic-{topic.id}"
            if len(source_url_to_store) > 500:
                source_url_to_store = source_url_to_store[:460] + f"#rt-{topic.id}-{uuid4().hex[:8]}"
        title = (c.get("title") or "").strip() or f"Tin liên quan: {topic.main_keyword}"
        snippet = (f"{title}. Theo dõi tự động theo chủ đề '{topic.name}'. Nguồn: {url}")[:500]
        sentiment_data = analyze_sentiment(title)
        snippet_hash = content_hash(snippet)
        article = NewsArticle(
            topic_id=topic.id,
            title=title[:500],
            content=snippet,
            summary=snippet[:280],
            source=source,
            source_url=source_url_to_store[:500],
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
            published_date=None,
            content_hash=snippet_hash,
        )
        if db.query(NewsArticle).filter(NewsArticle.source_url == article.source_url).first():
            continue
        try:
            with db.begin_nested():
                db.add(article)
                db.flush()
            saved_rows.append(
                {
                    "title": article.title,
                    "content": article.content,
                    "source": article.source,
                    "source_url": article.source_url,
                    "sentiment": article.sentiment,
                    "sentiment_score": article.sentiment_score,
                    "topic_id": topic.id,
                    "topic_name": topic.name,
                    "saved": True,
                    "fallback": True,
                }
            )
            count += 1
        except IntegrityError:
            continue
    if count:
        db.commit()
    return saved_rows


def _seed_from_feed_if_underfilled(
    *,
    db: Session,
    topic: Topic,
    topic_query: str,
    keywords: list[str],
    preferred_news_hosts: list[str],
    news_scope: str = "auto",
    target_count: int = 30,
) -> int:
    """
    Nếu crawl chính chưa đủ dữ liệu, seed thêm bài từ RSS host đã chọn để đảm bảo số lượng tối thiểu.
    Chỉ lấy bài relevance cao và chưa tồn tại trong topic.
    """
    current_count = db.query(NewsArticle).filter(NewsArticle.topic_id == topic.id).count()
    need = max(0, int(target_count) - int(current_count))
    if need <= 0:
        return 0

    pool = _fetch_vn_news_rss_candidates(
        topic_query,
        hosts=preferred_news_hosts or None,
        news_scope=news_scope,
        limit=max(120, need * 8),
    )
    saved = 0
    for c in pool:
        if saved >= need:
            break
        url = (c.get("url") or "").strip()
        title = (c.get("title") or "").strip()
        if not url or not title:
            continue
        if not _is_url_allowed_for_news_hosts(url, preferred_news_hosts):
            continue
        seed_text = f"{title} {url}"
        if _exclude_news_candidate_for_topic(topic_query, seed_text):
            continue
        relevance = _topic_relevance_score(seed_text, topic_query, keywords)
        if relevance < 0.52:
            continue
        exists = db.query(NewsArticle).filter(
            NewsArticle.topic_id == topic.id,
            NewsArticle.source_url == url,
        ).first()
        if exists:
            continue
        sentiment_data = analyze_sentiment(title)
        article = NewsArticle(
            topic_id=topic.id,
            title=title[:500],
            content=f"{title}. Bài được bổ sung từ RSS theo chủ đề '{topic_query}'.",
            summary=title[:280],
            source=c.get("host") or "news-rss",
            source_url=url[:500],
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
        )
        try:
            with db.begin_nested():
                db.add(article)
                db.flush()
            saved += 1
        except IntegrityError:
            continue
    db.flush()
    return saved


def _enforce_minimum_topic_articles(
    *,
    db: Session,
    topic: Topic,
    topic_query: str,
    keywords: list[str],
    preferred_news_hosts: list[str],
    news_scope: str = "auto",
    min_count: int = 10,
) -> int:
    """
    Chốt tối thiểu số bài trong topic.
    Nếu thiếu, tiếp tục seed từ RSS nhiều vòng đến khi đạt min_count hoặc hết nguồn phù hợp.
    """
    min_count = max(10, min(30, int(min_count)))
    total_saved = 0
    for _ in range(3):
        current = db.query(func.count(NewsArticle.id)).filter(NewsArticle.topic_id == topic.id).scalar() or 0
        if current >= min_count:
            break
        need = min_count - current
        saved = _seed_from_feed_if_underfilled(
            db=db,
            topic=topic,
            topic_query=topic_query,
            keywords=keywords,
            preferred_news_hosts=preferred_news_hosts,
            news_scope=news_scope,
            target_count=current + need,
        )
        total_saved += saved
        if saved <= 0:
            break
    return total_saved


def _backfill_comments_for_trending_articles(
    *,
    db: Session,
    current_user: User,
    topic: Topic,
    topic_query: str,
    keywords: list[str],
    max_articles: int = 30,
    min_comments_per_article: int = 5,
    comment_limit: int = 30,
    max_probe_articles: int = 5,
    target_total_new_comments: int = 80,
) -> int:
    """
    Khi đã có danh sách bài nhưng bình luận còn ít:
    - quét lại comment cho các bài khớp chủ đề tốt và chưa đủ comment
    - giúp phần xu hướng bình luận có dữ liệu ổn định hơn
    """
    rows = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic.id
    ).order_by(
        NewsArticle.created_at.desc(),
        NewsArticle.id.desc(),
    ).limit(max(5, min(50, max_articles))).all()
    updated_comments = 0
    probed = 0
    for article in rows:
        hay = f"{article.title or ''} {article.summary or ''} {article.content or ''}"
        if _topic_relevance_score(hay, topic_query, keywords) < 0.4:
            continue
        existing_count = db.query(func.count(Comment.id)).filter(
            Comment.news_article_id == article.id
        ).scalar() or 0
        if existing_count >= min_comments_per_article:
            continue
        if probed >= max(1, min(10, max_probe_articles)):
            break
        probed += 1
        try:
            _results, crawled_comments = run_crawl(
                urls=[article.source_url.split("#reputa-topic-", 1)[0]],
                db=db,
                current_user=current_user,
                topic_id=topic.id,
                source=article.source or "auto-monitor-backfill",
                max_chars=2200,
                crawl_comments=True,
                comment_limit=max(10, min(120, comment_limit)),
                crawl_timeout=12,
            )
            updated_comments += len(crawled_comments or [])
            if updated_comments >= max(20, min(200, target_total_new_comments)):
                break
        except Exception:
            continue
    return updated_comments


def _trend_readiness_metrics(db: Session, topic: Topic, snap_days: int) -> dict:
    """Ngưỡng insight xu hướng: đủ bài đạt relevance + đủ nguồn khác nhau."""
    start = datetime.utcnow() - timedelta(days=snap_days)
    min_k = int(getattr(settings, "TREND_INSIGHT_MIN_ARTICLES", 5))
    min_rel = float(getattr(settings, "TREND_INSIGHT_MIN_RELEVANCE", 0.42))
    min_src = int(getattr(settings, "TREND_INSIGHT_MIN_DISTINCT_SOURCES", 2))
    legacy = getattr(settings, "TREND_INSIGHT_COUNT_LEGACY_WITHOUT_SCORE", True)

    base_filters = (NewsArticle.topic_id == topic.id, NewsArticle.created_at >= start)
    if legacy:
        qual = (
            db.query(func.count(NewsArticle.id))
            .filter(*base_filters, or_(NewsArticle.relevance_score.is_(None), NewsArticle.relevance_score >= min_rel))
            .scalar()
            or 0
        )
    else:
        qual = (
            db.query(func.count(NewsArticle.id))
            .filter(*base_filters, NewsArticle.relevance_score >= min_rel)
            .scalar()
            or 0
        )

    rows = db.query(NewsArticle.source_url).filter(*base_filters).limit(500).all()
    hosts: set[str] = set()
    for (u,) in rows:
        h = _host_from_url(u or "").replace("www.", "").lower()
        if h:
            hosts.add(h)

    ready = int(qual) >= min_k and len(hosts) >= min_src
    msg = ""
    if not ready:
        if int(qual) < min_k:
            msg = (
                f"Chưa đủ tin để khẳng định xu hướng (cần ≥{min_k} bài đạt relevance trong ~{snap_days} ngày; hiện {qual}). "
                "Gợi ý: thêm biến thể từ khóa (SJC, giá vàng miếng…) hoặc bật thêm nguồn Kinh doanh."
            )
        elif len(hosts) < min_src:
            msg = (
                f"Mới có {len(hosts)} nguồn báo khác nhau — nên ≥{min_src} nguồn để insight đa chiều."
            )
    else:
        msg = "Đủ điều kiện để tóm tắt xu hướng (số bài + đa nguồn)."

    return {
        "trend_insight_ready": ready,
        "trend_insight_message": msg,
        "trend_qualified_articles": int(qual),
        "trend_distinct_sources": len(hosts),
        "trend_min_articles_config": min_k,
        "trend_min_sources_config": min_src,
    }


def _trend_readiness_from_rows(article_rows: list[NewsArticle], window_days: int) -> dict:
    """Cùng logic snapshot nhưng chỉ trên tập bài đã load (màn chi tiết)."""
    min_k = int(getattr(settings, "TREND_INSIGHT_MIN_ARTICLES", 5))
    min_rel = float(getattr(settings, "TREND_INSIGHT_MIN_RELEVANCE", 0.42))
    min_src = int(getattr(settings, "TREND_INSIGHT_MIN_DISTINCT_SOURCES", 2))
    legacy = getattr(settings, "TREND_INSIGHT_COUNT_LEGACY_WITHOUT_SCORE", True)

    qualified: list[NewsArticle] = []
    for a in article_rows:
        rs = getattr(a, "relevance_score", None)
        if legacy:
            if rs is None or float(rs) >= min_rel:
                qualified.append(a)
        else:
            if rs is not None and float(rs) >= min_rel:
                qualified.append(a)

    hosts: set[str] = set()
    for a in qualified:
        h = _host_from_url(a.source_url or "").replace("www.", "").lower()
        if h:
            hosts.add(h)

    ready = len(qualified) >= min_k and len(hosts) >= min_src
    msg = ""
    if not ready:
        if len(qualified) < min_k:
            msg = (
                f"Chưa đủ tin để khẳng định xu hướng (cần ≥{min_k} bài đạt relevance trong ~{window_days} ngày; hiện {len(qualified)})."
            )
        elif len(hosts) < min_src:
            msg = f"Mới có {len(hosts)} nguồn báo khác nhau — nên ≥{min_src} nguồn."
    else:
        msg = "Đủ điều kiện để tóm tắt xu hướng (số bài + đa nguồn)."

    return {
        "trend_insight_ready": ready,
        "trend_insight_message": msg,
        "trend_qualified_articles": len(qualified),
        "trend_distinct_sources": len(hosts),
        "trend_min_articles_config": min_k,
        "trend_min_sources_config": min_src,
    }


def _build_monitoring_topic_snapshot(db: Session, topic: Topic) -> MonitoringTopicOut:
    snap_days = max(1, min(30, int(getattr(settings, "MONITORING_TOPIC_SNAPSHOT_DAYS", 7) or 7)))
    start = datetime.utcnow() - timedelta(days=snap_days)
    articles_win = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic.id,
        NewsArticle.created_at >= start,
    ).scalar() or 0
    comments_win = db.query(func.count(Comment.id)).join(NewsArticle).filter(
        NewsArticle.topic_id == topic.id,
        Comment.created_at >= start,
    ).scalar() or 0
    neg_articles = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic.id,
        NewsArticle.created_at >= start,
        NewsArticle.sentiment == "negative",
    ).scalar() or 0
    neg_comments = db.query(func.count(Comment.id)).join(NewsArticle).filter(
        NewsArticle.topic_id == topic.id,
        Comment.created_at >= start,
        Comment.sentiment == "negative",
    ).scalar() or 0

    total_mentions = articles_win + comments_win
    negative_mentions = neg_articles + neg_comments
    negative_ratio = round((negative_mentions / total_mentions) * 100, 2) if total_mentions else 0.0
    status = "stable"
    if negative_ratio >= 45:
        status = "alert"
    elif negative_ratio >= 25:
        status = "watch"

    tr = _trend_readiness_metrics(db, topic, snap_days)
    return MonitoringTopicOut(
        topic_id=topic.id,
        topic_name=topic.name,
        platforms=json.loads(topic.monitor_platforms) if topic.monitor_platforms else ["news"],
        intent_keywords=json.loads(topic.intent_keywords) if topic.intent_keywords else [topic.main_keyword],
        interval_minutes=max(1, min(30, int(topic.auto_monitor_interval_minutes or 15))),
        auto_monitor_enabled=bool(topic.auto_monitor_enabled),
        last_auto_crawled_at=topic.last_auto_crawled_at,
        recent_articles_7d=articles_win,
        recent_comments_7d=comments_win,
        negative_ratio_7d=negative_ratio,
        status=status,
        **tr,
    )


def _overview_for_topic_content(
    topic_name: str,
    article_rows: list[NewsArticle],
    comment_rows: list[Comment],
    trend_readiness: dict | None = None,
) -> dict:
    total_articles = len(article_rows)
    total_comments = len(comment_rows)

    article_sentiment = {"positive": 0, "neutral": 0, "negative": 0}
    for article in article_rows:
        label = (article.sentiment or "neutral").lower()
        if label not in article_sentiment:
            label = "neutral"
        article_sentiment[label] += 1

    comment_dicts = [
        {
            "comment_text": c.comment_text,
            "sentiment": c.sentiment,
            "username": c.username,
        }
        for c in comment_rows
    ]
    comment_trend = analyze_comment_trends(comment_dicts) if comment_dicts else None
    ratio = (comment_trend or {}).get("ratio", {})

    if ratio:
        positive_ratio = ratio.get("positive", 0)
        neutral_ratio = ratio.get("neutral", 0)
        negative_ratio = ratio.get("negative", 0)
        dominant = (comment_trend or {}).get("dominant_sentiment", "neutral")
        trend_summary = (comment_trend or {}).get("summary", "")
        top_keywords = (comment_trend or {}).get("top_keywords", [])
    else:
        total_mentions = max(1, total_articles)
        positive_ratio = round((article_sentiment["positive"] / total_mentions) * 100)
        neutral_ratio = round((article_sentiment["neutral"] / total_mentions) * 100)
        negative_ratio = round((article_sentiment["negative"] / total_mentions) * 100)
        dominant = (
            "negative"
            if article_sentiment["negative"] >= max(article_sentiment["positive"], article_sentiment["neutral"])
            else ("positive" if article_sentiment["positive"] > article_sentiment["neutral"] else "neutral")
        )
        trend_summary = f"Dữ liệu bình luận chưa nhiều. Xu hướng hiện tại của chủ đề '{topic_name}' dựa trên bài viết là {dominant}."
        top_keywords = []

    source_counter: dict[str, int] = {}
    for article in article_rows:
        source = (article.source or "unknown").strip()
        source_counter[source] = source_counter.get(source, 0) + 1
    top_sources = [src for src, _ in sorted(source_counter.items(), key=lambda x: x[1], reverse=True)[:5]]

    core_intelligence = _build_topic_core_intelligence(topic_name, article_rows, comment_rows)

    out = {
        "total_articles": total_articles,
        "total_comments": total_comments,
        "positive_ratio": positive_ratio,
        "neutral_ratio": neutral_ratio,
        "negative_ratio": negative_ratio,
        "dominant_sentiment": dominant,
        "trend_summary": trend_summary,
        "top_keywords": top_keywords,
        "top_sources": top_sources,
        "core_intelligence": core_intelligence,
    }
    if trend_readiness:
        out["trend_readiness"] = trend_readiness
    return out


BANK_ALIASES: dict[str, list[str]] = {
    "Vietcombank": ["vietcombank", "vcb", "ngân hàng ngoại thương"],
    "BIDV": ["bidv", "ngân hàng đầu tư và phát triển"],
    "VietinBank": ["vietinbank", "ctg", "công thương"],
    "Agribank": ["agribank", "nông nghiệp"],
    "Techcombank": ["techcombank", "tcb"],
    "MB": ["mb bank", "mbbank", "m quân đội", "ngân hàng quân đội"],
    "ACB": ["acb", "á châu"],
    "VPBank": ["vpbank", "vpb"],
    "HDBank": ["hdbank"],
    "Sacombank": ["sacombank", "stb"],
    "SHB": ["shb"],
    "VIB": ["vib"],
    "TPBank": ["tpbank", "tp bank"],
    "MSB": ["msb"],
    "OCB": ["ocb"],
    "Eximbank": ["eximbank", "eib"],
}


NEGATIVE_ENTITY_TERMS = ["lỗ", "nợ xấu", "siết nợ", "rủi ro", "thua lỗ", "cảnh báo", "giảm", "phạt", "suy giảm", "áp lực"]
POSITIVE_ENTITY_TERMS = ["lãi", "tăng trưởng", "uy tín", "an toàn", "lợi nhuận", "tích cực", "ổn định", "tăng", "được vinh danh"]


def _sentence_windows(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+|[\n\r]+", cleaned) if len(s.strip()) >= 20]


def _extract_percent_facts(text: str, query: str = "") -> list[dict]:
    facts: list[dict] = []
    folded_query = _fold_text(query or "")
    rate_context = any(word in folded_query for word in ["lai suat", "gia", "ty gia", "thue", "phi", "hoc phi"])
    for sentence in _sentence_windows(text):
        for match in re.finditer(r"(?<!\d)(\d{1,2}(?:[,.]\d{1,2})?)\s*(?:%|%/năm|%/nam|phần trăm)", sentence, flags=re.IGNORECASE):
            value = match.group(1).replace(",", ".")
            label = "Tỷ lệ/lãi suất" if rate_context or "lãi suất" in sentence.lower() else "Số liệu %"
            facts.append({
                "label": label,
                "value": f"{value}%",
                "context": sentence[:260],
            })
            if len(facts) >= 10:
                return facts
    return facts


def _extract_bank_intelligence(articles: list[NewsArticle], comments: list[Comment], topic_name: str) -> dict:
    bank_stats: dict[str, dict] = {
        name: {"mentions": 0, "positive": 0, "negative": 0, "evidence": []}
        for name in BANK_ALIASES
    }
    rate_facts: list[dict] = []
    all_text_parts: list[str] = []
    for article in articles:
        text = f"{article.title or ''}. {article.summary or ''}. {article.content or ''}"
        all_text_parts.append(text)
        folded = _fold_text(text.lower())
        for bank, aliases in BANK_ALIASES.items():
            if not any(_fold_text(alias) in folded for alias in aliases):
                continue
            stat = bank_stats[bank]
            stat["mentions"] += 1
            local_sentiment = (article.sentiment or "neutral").lower()
            if any(term in folded for term in [_fold_text(x) for x in NEGATIVE_ENTITY_TERMS]) or local_sentiment == "negative":
                stat["negative"] += 1
            if any(term in folded for term in [_fold_text(x) for x in POSITIVE_ENTITY_TERMS]) or local_sentiment == "positive":
                stat["positive"] += 1
            if len(stat["evidence"]) < 3:
                stat["evidence"].append({
                    "title": article.title,
                    "source": article.source,
                    "url": article.source_url,
                    "sentiment": article.sentiment,
                })
        for fact in _extract_percent_facts(text, topic_name):
            context_folded = _fold_text(fact["context"].lower())
            if any(word in context_folded for word in ["lai suat", "gui", "tiet kiem", "cho vay", "ngan hang", "tin dung"]):
                rate_facts.append({
                    **fact,
                    "source": article.source,
                    "article_title": article.title,
                    "url": article.source_url,
                })
    ranked = [
        {
            "name": bank,
            "mentions": stat["mentions"],
            "positive": stat["positive"],
            "negative": stat["negative"],
            "reputation_score": max(0, min(100, 50 + stat["positive"] * 12 - stat["negative"] * 15 + min(stat["mentions"], 5) * 3)),
            "evidence": stat["evidence"],
        }
        for bank, stat in bank_stats.items()
        if stat["mentions"] > 0
    ]
    ranked.sort(key=lambda x: (x["reputation_score"], x["mentions"]), reverse=True)
    high = [x for x in ranked if x["reputation_score"] >= 60][:5]
    low = sorted([x for x in ranked if x["negative"] > 0 or x["reputation_score"] < 50], key=lambda x: (x["reputation_score"], -x["mentions"]))[:5]
    unique_rate_facts = []
    seen = set()
    for fact in rate_facts:
        key = (fact.get("value"), fact.get("context"))
        if key in seen:
            continue
        seen.add(key)
        unique_rate_facts.append(fact)
        if len(unique_rate_facts) >= 12:
            break
    return {
        "type": "banking_interest",
        "title": "Bản tóm tắt ngân hàng và lãi suất",
        "summary": (
            f"Hệ thống tìm thấy {len(ranked)} ngân hàng được nhắc tới trong dữ liệu đã crawl. "
            "Các đánh giá dưới đây dựa trên tần suất nhắc tới, sentiment và ngữ cảnh trong bài/comment, không phải xếp hạng tín nhiệm chính thức."
        ),
        "entities": ranked,
        "high_reputation": high,
        "low_reputation": low,
        "rate_facts": unique_rate_facts,
        "rag_notes": [
            "Chỉ trả lời lãi suất/ngân hàng khi có evidence trong rate_facts hoặc evidence của entity.",
            "Nếu thiếu số liệu mới, cần nói rõ dữ liệu crawl hiện chưa ghi nhận lãi suất cụ thể.",
        ],
    }


def _extract_generic_topic_intelligence(topic_name: str, articles: list[NewsArticle], comments: list[Comment]) -> dict:
    facts: list[dict] = []
    entities: dict[str, dict] = {}
    for article in articles:
        text = f"{article.title or ''}. {article.summary or ''}. {article.content or ''}"
        for fact in _extract_percent_facts(text, topic_name):
            facts.append({**fact, "source": article.source, "article_title": article.title, "url": article.source_url})
        for candidate in re.findall(r"\b[A-ZĐ][\wÀ-ỹĐđ&.-]{2,}(?:\s+[A-ZĐ][\wÀ-ỹĐđ&.-]{2,}){0,3}", article.title or ""):
            if len(candidate) < 3 or candidate.lower() in {"theo", "ngày"}:
                continue
            item = entities.setdefault(candidate, {"name": candidate, "mentions": 0, "positive": 0, "negative": 0, "evidence": []})
            item["mentions"] += 1
            if article.sentiment == "positive":
                item["positive"] += 1
            if article.sentiment == "negative":
                item["negative"] += 1
            if len(item["evidence"]) < 2:
                item["evidence"].append({"title": article.title, "source": article.source, "url": article.source_url})
    ranked_entities = sorted(entities.values(), key=lambda x: x["mentions"], reverse=True)[:10]
    unique_facts = []
    seen = set()
    for fact in facts:
        key = (fact.get("value"), fact.get("context"))
        if key in seen:
            continue
        seen.add(key)
        unique_facts.append(fact)
        if len(unique_facts) >= 12:
            break
    top_negative = [
        {"text": c.comment_text, "username": c.username, "article_url": c.article_url}
        for c in comments
        if (c.sentiment or "").lower() == "negative"
    ][:5]
    return {
        "type": "generic_topic",
        "title": f"Bản tóm tắt cốt lõi: {topic_name}",
        "summary": "Tóm tắt này được trích xuất từ bài báo và bình luận đã crawl, ưu tiên số liệu, tổ chức/cá nhân được nhắc tới và tín hiệu rủi ro.",
        "entities": ranked_entities,
        "key_facts": unique_facts,
        "risk_signals": top_negative,
        "rag_notes": [
            "Ưu tiên trả lời bằng key_facts/entities có evidence.",
            "Không suy diễn số liệu nếu key_facts không có ngữ cảnh rõ.",
        ],
    }


def _build_topic_core_intelligence(topic_name: str, articles: list[NewsArticle], comments: list[Comment]) -> dict:
    folded_name = _fold_text(topic_name or "")
    if any(word in folded_name for word in ["ngan hang", "lai suat", "tin dung"]):
        return _extract_bank_intelligence(articles, comments, topic_name)
    return _extract_generic_topic_intelligence(topic_name, articles, comments)


def _build_suggestions(topic_query: str, trend: dict, articles: list[dict], keywords: list[str]) -> list[str]:
    suggestions: list[str] = []
    ratio = trend.get("ratio") or {}
    neg_ratio = int(ratio.get("negative", 0) or 0)
    pos_ratio = int(ratio.get("positive", 0) or 0)
    dominant = trend.get("dominant_sentiment", "neutral")

    if neg_ratio >= 45 or dominant == "negative":
        suggestions.append("Ưu tiên xử lý phản hồi tiêu cực trong 24h và cập nhật thông điệp chính thức nhất quán.")
    if "mua" in topic_query.lower() or "giá" in topic_query.lower():
        suggestions.append("Nhóm nhu cầu mua sắm: làm rõ so sánh giá, ưu/nhược điểm và độ tin cậy nguồn bán.")
    if any(word in topic_query.lower() for word in ["scandal", "khủng hoảng", "phốt"]):
        suggestions.append("Nhóm khủng hoảng: theo dõi nhịp tăng bình luận tiêu cực theo giờ và chuẩn bị thông điệp phản hồi 3 bước.")
    if pos_ratio >= 50:
        suggestions.append("Tận dụng nội dung tích cực để lan tỏa thông điệp chủ động và giảm nhiễu thông tin.")
    if keywords:
        suggestions.append(f"Tập trung theo dõi sâu các từ khóa: {', '.join(keywords[:5])}.")
    if articles:
        suggestions.append("Ưu tiên nguồn đang có nhiều bài mới để tăng độ phủ giám sát theo thời gian thực.")
    return suggestions[:5]


@router.post("/social", response_model=list[CrawlResultOut])
async def ingest_social_posts(
    payload: SocialIngestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Ingest social posts (manual/API) and run sentiment analysis.
    """
    if not payload.posts:
        raise HTTPException(status_code=400, detail="Danh sách bài viết rỗng")

    topic = None
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        related = json.loads(topic.related_keywords) if topic.related_keywords else []
        exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)
        related = exclude = []

    results: list[CrawlResultOut] = []
    histories: list[AnalysisHistory] = []
    for idx, post in enumerate(payload.posts, start=1):
        text = (post.text or "").strip()
        if not text:
            continue
        if apply_rules and topic:
            matched, _ = match_topic(
                text=text,
                main_keyword=topic.main_keyword,
                related_keywords=related,
                exclude_keywords=exclude,
            )
            if not matched:
                continue

        sentiment_data = await analyze_sentiment_async(text)
        source_name = post.source or "social"
        source_url = post.source_url or f"social://{uuid4()}"
        exists = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
        saved = False
        if topic and not exists:
            article = NewsArticle(
                topic_id=topic.id,
                title=f"Social Post #{idx}",
                content=text,
                summary=text[:280],
                source=source_name,
                source_url=source_url,
                author=post.author,
                published_date=post.published_date,
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
            )
            db.add(article)
            saved = True

        histories.append(AnalysisHistory(
            user_id=current_user.id,
            title=f"Social Post #{idx}",
            content=text,
            input_text=text,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
        ))

        results.append(CrawlResultOut(
            title=f"Social Post #{idx}",
            content=text,
            source=source_name,
            source_url=source_url,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
            saved=saved,
        ))

    if histories:
        db.add_all(histories)
    db.commit()

    return results


@router.post("/monitoring/setup", response_model=MonitoringSetupOut)
def setup_monitoring_topic(
    payload: MonitoringSetupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    platforms = [p.lower().strip() for p in payload.platforms if p and p.lower().strip()]
    if not platforms:
        raise HTTPException(status_code=400, detail="Vui lòng chọn ít nhất 1 nền tảng theo dõi")
    invalid = [p for p in platforms if p not in SUPPORTED_PLATFORMS]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Nền tảng không hỗ trợ: {', '.join(invalid)}")

    interval_minutes = max(1, min(30, int(payload.auto_monitor_interval_minutes)))
    requested_news_scope = "global" if bool(getattr(payload, "include_foreign_news", False)) else "auto"
    if "news" in platforms:
        requested_news_hosts = monitoring_news_hosts_for_topic_setup(getattr(payload, "news_sources", None))
    else:
        requested_news_hosts = _normalize_news_sources(payload.news_sources)
    effective_topic_query = _compose_effective_monitoring_query(payload.topic_name, payload.topic_query)
    if not (effective_topic_query or "").strip():
        raise HTTPException(status_code=400, detail="Vui lòng nhập tên chủ đề hoặc mô tả quan tâm")
    keywords = _normalize_interest_keywords(effective_topic_query)
    if not keywords:
        raise HTTPException(status_code=400, detail="Không thể trích xuất từ khóa từ chủ đề đã nhập")

    topic = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.name == payload.topic_name.strip(),
    ).first()

    if topic:
        topic.main_keyword = keywords[0]
        topic.related_keywords = json.dumps(keywords[1:], ensure_ascii=False)
        topic.intent_keywords = json.dumps(keywords, ensure_ascii=False)
        topic.monitor_platforms = json.dumps(platforms, ensure_ascii=False)
        topic.description = _compose_topic_description(
            effective_topic_query,
            requested_news_hosts if "news" in platforms else [],
            requested_news_scope if "news" in platforms else "auto",
        )
        topic.auto_monitor_enabled = payload.auto_monitor_enabled
        topic.auto_monitor_interval_minutes = interval_minutes
        topic.is_active = True
    else:
        topic = Topic(
            user_id=current_user.id,
            name=payload.topic_name.strip(),
            main_keyword=keywords[0],
            related_keywords=json.dumps(keywords[1:], ensure_ascii=False),
            exclude_keywords=json.dumps([], ensure_ascii=False),
            category="Theo dõi tự động",
            description=_compose_topic_description(
                effective_topic_query,
                requested_news_hosts if "news" in platforms else [],
                requested_news_scope if "news" in platforms else "auto",
            ),
            intent_keywords=json.dumps(keywords, ensure_ascii=False),
            monitor_platforms=json.dumps(platforms, ensure_ascii=False),
            auto_monitor_enabled=payload.auto_monitor_enabled,
            auto_monitor_interval_minutes=interval_minutes,
        )
        db.add(topic)
        db.flush()

    stable_news_mode = ("news" in platforms and len(platforms) == 1)
    vnexpress_only_mode = _is_vnexpress_only_mode(platforms, requested_news_hosts)
    quick_news_mode = ("news" in platforms and len(platforms) > 1)
    stable_top_n = _stable_news_target_count(payload.max_urls, vnexpress_only_mode) if stable_news_mode else 0
    if "news" in platforms:
        # Setup lại chủ đề thì làm sạch bài cũ để tránh hiển thị lẫn nội dung trái chủ đề.
        _purge_topic_articles(db, topic.id)
    else:
        _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
    if stable_news_mode:
        candidates, selected_rss_urls = _select_rss_news_top_urls(
            topic_query=effective_topic_query,
            news_hosts=requested_news_hosts,
            news_scope=requested_news_scope,
            top_n=stable_top_n,
        )
        validated_urls = selected_rss_urls[:stable_top_n]
    else:
        candidates = _collect_platform_candidates(
            keywords,
            platforms,
            limit_per_query=4,
            topic_query=effective_topic_query,
            news_hosts=requested_news_hosts,
            news_scope=requested_news_scope,
        )
        unique_urls = _select_top_trending_urls(candidates, max_urls=max(5, min(30, payload.max_urls)))
        if "news" in platforms:
            unique_urls = [u for u in unique_urls if _is_url_allowed_for_news_hosts(u, requested_news_hosts)]
        validated_urls, _rejected_urls = _prevalidate_urls_by_content(
            unique_urls,
            topic_query=effective_topic_query,
            keywords=keywords,
            max_check=min(4, len(unique_urls)),
            timeout_seconds=5,
            fast_mode=("news" in platforms),
        )
    crawl_run = _create_crawl_run(
        db,
        user_id=current_user.id,
        topic_id=topic.id,
        trigger_type="setup",
        candidates=candidates,
        selected_urls=validated_urls,
    )

    articles: list[dict] = []
    comments = []
    fallback_saved_count = 0
    try:
        if stable_news_mode:
            # Fast-first UX: lưu ngay top candidate để UI hiển thị tức thì, không block request.
            articles = _fallback_ingest_from_candidates(
                db=db,
                topic=topic,
                source="auto-monitor-fast-first",
                candidates=candidates,
                topic_query=effective_topic_query,
                keywords=keywords,
                min_relevance=0.45,
                limit=max(10, stable_top_n),
            )
            fallback_saved_count = len(articles)
            deep_articles, deep_comments = _run_auto_monitor_crawl(
                db=db,
                current_user=current_user,
                topic_id=topic.id,
                urls=validated_urls[:max(12, min(20, stable_top_n))],
                source="auto-monitor-deep",
                crawl_comments=bool(payload.crawl_comments),
                comment_limit=max(10, min(80, payload.comment_limit)),
                target_articles=max(10, min(20, stable_top_n)),
                max_probe_urls=max(12, min(20, stable_top_n)),
                crawl_timeout_seconds=11,
                time_budget_seconds=48,
            )
            if deep_articles:
                merged_by_url: dict[str, dict] = {}
                for item in (articles + deep_articles):
                    key = (item.get("source_url") or "").split("#reputa-topic-", 1)[0].strip()
                    if not key:
                        continue
                    prev = merged_by_url.get(key)
                    if not prev:
                        merged_by_url[key] = item
                        continue
                    prev_content = len(prev.get("content") or "")
                    cur_content = len(item.get("content") or "")
                    if cur_content > prev_content:
                        merged_by_url[key] = item
                articles = list(merged_by_url.values())[:max(10, stable_top_n)]
            comments.extend(deep_comments or [])
            # Bỏ qua backfill nếu đã đủ bình luận từ crawl sâu (cùng API Tuổi Trẻ/VnEx... như run_crawl).
            n_comm = len(deep_comments or [])
            if payload.crawl_comments and n_comm < 32:
                added_comments = _backfill_comments_for_trending_articles(
                    db=db,
                    current_user=current_user,
                    topic=topic,
                    topic_query=effective_topic_query,
                    keywords=keywords,
                    max_articles=max(8, min(20, stable_top_n)),
                    min_comments_per_article=5,
                    comment_limit=max(10, min(80, payload.comment_limit)),
                    max_probe_articles=2,
                    target_total_new_comments=36,
                )
                if added_comments:
                    comments = db.query(Comment).join(NewsArticle).filter(
                        NewsArticle.topic_id == topic.id
                    ).order_by(Comment.created_at.desc(), Comment.id.desc()).limit(120).all()
            _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
            _cleanup_old_topic_articles(db, topic.id, keep_limit=_topic_article_keep_limit(max(10, stable_top_n)))
        elif validated_urls:
            articles, comments = _run_auto_monitor_crawl(
                db=db,
                current_user=current_user,
                topic_id=topic.id,
                urls=validated_urls,
                source="auto-monitor",
                crawl_comments=bool(payload.crawl_comments and (vnexpress_only_mode or not quick_news_mode)),
                comment_limit=max(20, min(120, payload.comment_limit)) if stable_news_mode else max(5, min(120, payload.comment_limit)),
                target_articles=stable_top_n if stable_news_mode else max(5, min(30, payload.max_urls)),
                max_probe_urls=max(stable_top_n * 2, 24) if stable_news_mode else max(12, min(40, payload.max_urls * 3)),
                crawl_timeout_seconds=10 if "news" in platforms else 12,
                time_budget_seconds=55,
            )
            if not articles:
                articles = _fallback_ingest_from_candidates(
                    db=db,
                    topic=topic,
                    source="auto-monitor-fallback",
                    candidates=candidates,
                    topic_query=effective_topic_query,
                    keywords=keywords,
                    min_relevance=0.45 if stable_news_mode else 0.3,
                    limit=max(2, min(10, payload.max_urls)),
                )
                fallback_saved_count = len(articles)
            if not stable_news_mode and not quick_news_mode:
                seeded_from_feed = _seed_from_feed_if_underfilled(
                    db=db,
                    topic=topic,
                    topic_query=effective_topic_query,
                    keywords=keywords,
                    preferred_news_hosts=requested_news_hosts,
                    news_scope=requested_news_scope,
                    target_count=max(10, min(30, payload.max_urls)),
                )
                fallback_saved_count += seeded_from_feed
            if payload.crawl_comments and (vnexpress_only_mode or not quick_news_mode):
                _backfill_comments_for_trending_articles(
                    db=db,
                    current_user=current_user,
                    topic=topic,
                    topic_query=effective_topic_query,
                    keywords=keywords,
                    max_articles=stable_top_n if stable_news_mode else max(10, min(30, payload.max_urls)),
                    min_comments_per_article=10 if vnexpress_only_mode else (8 if stable_news_mode else 5),
                    comment_limit=max(20, min(120, payload.comment_limit)) if stable_news_mode else max(10, min(120, payload.comment_limit)),
                    max_probe_articles=6 if stable_news_mode else 4,
                    target_total_new_comments=180 if vnexpress_only_mode else (120 if stable_news_mode else 60),
                )
            _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
            _cleanup_old_topic_articles(
                db,
                topic.id,
                keep_limit=_topic_article_keep_limit(max(10, stable_top_n) if stable_news_mode else int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50))),
            )
        else:
            if vnexpress_only_mode or not quick_news_mode:
                seeded_from_feed = _seed_from_feed_if_underfilled(
                    db=db,
                    topic=topic,
                    topic_query=effective_topic_query,
                    keywords=keywords,
                    preferred_news_hosts=requested_news_hosts,
                    news_scope=requested_news_scope,
                    target_count=stable_top_n if vnexpress_only_mode else max(10, min(30, payload.max_urls)),
                )
                fallback_saved_count += seeded_from_feed
                if payload.crawl_comments:
                    _backfill_comments_for_trending_articles(
                        db=db,
                        current_user=current_user,
                        topic=topic,
                        topic_query=effective_topic_query,
                        keywords=keywords,
                        max_articles=stable_top_n if vnexpress_only_mode else max(10, min(30, payload.max_urls)),
                        min_comments_per_article=10 if vnexpress_only_mode else 5,
                        comment_limit=max(10, min(120, payload.comment_limit)),
                        max_probe_articles=4,
                        target_total_new_comments=150 if vnexpress_only_mode else 60,
                    )
            _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
            _cleanup_old_topic_articles(
                db,
                topic.id,
                keep_limit=_topic_article_keep_limit(
                    max(int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50)), stable_top_n)
                    if vnexpress_only_mode
                    else int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50))
                ),
            )

        if not stable_news_mode and not quick_news_mode:
            _enforce_minimum_topic_articles(
                db=db,
                topic=topic,
                topic_query=effective_topic_query,
                keywords=keywords,
                preferred_news_hosts=requested_news_hosts,
                news_scope=requested_news_scope,
                min_count=max(10, min(30, payload.max_urls)),
            )
        _finalize_crawl_run(
            db,
            run=crawl_run,
            success_count=len(articles),
            selected_urls=validated_urls,
            crawled_articles=articles,
            comments_count=len(comments),
            fallback_saved_count=fallback_saved_count,
        )
    except Exception as e:
        _finalize_crawl_run(
            db,
            run=crawl_run,
            success_count=0,
            selected_urls=validated_urls,
            crawled_articles=[],
            comments_count=0,
            fallback_saved_count=0,
            error_message=str(e),
        )
        raise

    comment_dicts = [
        {
            "comment_text": c.comment_text,
            "sentiment": c.sentiment,
            "username": getattr(c, "username", None),
        }
        for c in comments
    ]
    community_trend = analyze_comment_trends(comment_dicts) if comment_dicts else {
        "summary": "Chưa đủ dữ liệu bình luận; hệ thống đang tiếp tục thu thập thêm.",
        "dominant_sentiment": "neutral",
        "top_keywords": keywords[:5],
        "insight": "",
        "ratio": {"positive": 0, "neutral": 100, "negative": 0},
    }

    suggestions = _build_suggestions(effective_topic_query, community_trend, articles, keywords)
    topic.last_auto_crawled_at = datetime.utcnow()
    db.commit()
    db.refresh(topic)

    source_results = []
    if stable_news_mode:
        for c in (candidates or [])[:stable_top_n]:
            source_results.append({
                "title": (c.get("title") or "").strip(),
                "url": (c.get("url") or "").strip(),
                "source": (c.get("host") or c.get("source_host") or "").strip(),
            })

    return MonitoringSetupOut(
        topic_id=topic.id,
        topic_name=topic.name,
        extracted_keywords=keywords,
        generated_urls=validated_urls[:stable_top_n] if stable_news_mode else validated_urls,
        source_results=source_results,
        google_news_results=source_results,
        articles_count=len(articles),
        comments_count=len(comments),
        community_trend=community_trend,
        suggestions=suggestions,
    )


@router.get("/monitoring/topics", response_model=list[MonitoringTopicOut])
async def list_monitoring_topics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    include_paused: bool = Query(False, description="Include topics with auto_monitor_enabled=False"),
):
    q = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True,
    )
    if not include_paused:
        q = q.filter(Topic.auto_monitor_enabled == True)
    topics = q.order_by(Topic.updated_at.desc()).all()
    return [_build_monitoring_topic_snapshot(db, topic) for topic in topics]


@router.get("/monitoring/topics/{topic_id}/content", response_model=MonitoringTopicDetailOut)
async def get_monitoring_topic_content(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    days: int = 7,
    article_limit: int = 20,
    comment_limit: int = 50,
):
    window_days = max(1, min(30, int(days)))
    article_limit = max(5, min(30, int(article_limit)))
    comment_limit = max(10, min(100, int(comment_limit)))

    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id,
        Topic.is_active == True,
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề theo dõi")

    _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
    db.commit()

    start_date = datetime.utcnow() - timedelta(days=window_days)
    article_rows = db.query(NewsArticle).filter(
        NewsArticle.topic_id == topic.id,
        NewsArticle.created_at >= start_date,
    ).order_by(NewsArticle.created_at.desc()).limit(article_limit).all()

    article_ids = [a.id for a in article_rows]
    comment_rows = []
    if article_ids:
        comment_rows = db.query(Comment).filter(
            Comment.news_article_id.in_(article_ids),
        ).order_by(Comment.created_at.desc()).limit(comment_limit).all()

    article_comment_counts = {
        row[0]: row[1]
        for row in db.query(
            Comment.news_article_id,
            func.count(Comment.id),
        ).filter(
            Comment.news_article_id.in_(article_ids) if article_ids else False
        ).group_by(Comment.news_article_id).all()
    } if article_ids else {}

    articles_payload = [
        MonitoringArticleOut(
            article_id=article.id,
            title=article.title or "Không tiêu đề",
            source=article.source or "unknown",
            source_url=article.source_url or "",
            sentiment=article.sentiment or "neutral",
            sentiment_score=article.sentiment_score,
            published_at=article.created_at,
            summary=article.summary or (article.content[:240] if article.content else ""),
            content_preview=(article.content[:1400] if article.content else None),
            comments_count=article_comment_counts.get(article.id, 0),
            relevance_score=getattr(article, "relevance_score", None),
        )
        for article in article_rows
    ]

    article_map = {a.id: a for a in article_rows}
    comments_payload = [
        MonitoringCommentOut(
            comment_id=comment.id,
            article_id=comment.news_article_id,
            source=comment.source or "unknown",
            username=comment.username,
            comment_text=comment.comment_text,
            sentiment=comment.sentiment or "neutral",
            sentiment_score=comment.sentiment_score,
            created_at=comment.created_at,
            article_title=article_map.get(comment.news_article_id).title if article_map.get(comment.news_article_id) else None,
            article_url=article_map.get(comment.news_article_id).source_url if article_map.get(comment.news_article_id) else None,
        )
        for comment in comment_rows
    ]

    # Chỉ giữ bài liên quan mạnh theo topic để tránh lẫn bài sai nội dung.
    filtered_articles_payload: list[MonitoringArticleOut] = []
    allowed_article_ids: set[int] = set()
    intent_kw = json.loads(topic.intent_keywords) if topic.intent_keywords else []
    raw_seed = _topic_query_text_from_description(
        topic.description or "",
        intent_kw[0] if intent_kw else topic.main_keyword,
    )
    topic_text = _compose_effective_monitoring_query(topic.name, raw_seed)
    keywords = _normalize_interest_keywords(topic_text) or [topic.main_keyword]
    rel_gate = 0.32 if _monitoring_topic_implies_cyber(topic_text) else 0.45
    for a in articles_payload:
        hay = f"{a.title or ''} {a.summary or ''} {a.source_url or ''}"
        if _exclude_news_candidate_for_topic(topic_text, hay):
            continue
        if a.relevance_score is not None:
            rel = float(a.relevance_score)
        else:
            rel = _topic_relevance_score(hay, topic_text, keywords)
        if rel >= rel_gate:
            filtered_articles_payload.append(a)
            allowed_article_ids.add(a.article_id)
    if len(filtered_articles_payload) < 10 and len(articles_payload) >= 10:
        ranked = sorted(
            articles_payload,
            key=lambda a: _topic_relevance_score(
                f"{a.title or ''} {a.summary or ''} {a.source_url or ''}",
                topic_text,
                keywords,
            ),
            reverse=True,
        )
        filtered_articles_payload = ranked[:10]
        allowed_article_ids = {x.article_id for x in filtered_articles_payload}

    comments_payload = [c for c in comments_payload if c.article_id in allowed_article_ids]

    tr_local = _trend_readiness_from_rows(article_rows, window_days)
    return MonitoringTopicDetailOut(
        topic_id=topic.id,
        topic_name=topic.name,
        window_days=window_days,
        overview=_overview_for_topic_content(topic.name, article_rows, comment_rows, trend_readiness=tr_local),
        articles=filtered_articles_payload if filtered_articles_payload else articles_payload,
        comments=comments_payload,
    )


@router.get("/monitoring/topics/{topic_id}/debug", response_model=list[CrawlRunDebugOut])
async def get_monitoring_topic_debug_runs(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    limit: int = 20,
):
    limit = max(5, min(50, int(limit)))
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id,
        Topic.is_active == True,
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề theo dõi")

    rows = db.query(CrawlRun).filter(
        CrawlRun.topic_id == topic.id,
        CrawlRun.user_id == current_user.id,
    ).order_by(CrawlRun.started_at.desc()).limit(limit).all()

    payload: list[CrawlRunDebugOut] = []
    for row in rows:
        selected_urls = json.loads(row.selected_urls_json) if row.selected_urls_json else []
        failed_urls = json.loads(row.failed_urls_json) if row.failed_urls_json else []
        payload.append(
            CrawlRunDebugOut(
                run_id=row.id,
                trigger_type=row.trigger_type,
                status=row.status,
                started_at=row.started_at,
                finished_at=row.finished_at,
                total_candidates=row.total_candidates or 0,
                selected_urls_count=row.selected_urls_count or 0,
                crawled_success_count=row.crawled_success_count or 0,
                crawled_failed_count=row.crawled_failed_count or 0,
                comments_count=row.comments_count or 0,
                fallback_saved_count=row.fallback_saved_count or 0,
                selected_urls=selected_urls,
                failed_urls=failed_urls,
                error_message=row.error_message,
            )
        )
    return payload


@router.post("/monitoring/topics/{topic_id}/refresh", response_model=MonitoringSetupOut)
def refresh_monitoring_topic(
    topic_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id,
        Topic.is_active == True,
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề theo dõi")
    _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
    db.commit()

    raw_keywords = json.loads(topic.intent_keywords) if topic.intent_keywords else [topic.main_keyword]
    raw_seed = _topic_query_text_from_description(topic.description or "", raw_keywords[0] if raw_keywords else topic.main_keyword)
    topic_seed = _compose_effective_monitoring_query(topic.name, raw_seed)
    keywords = _normalize_interest_keywords(topic_seed) or [topic.main_keyword]
    platforms = json.loads(topic.monitor_platforms) if topic.monitor_platforms else ["news"]
    preferred_news_hosts = _news_hosts_from_topic_description(topic.description or "")
    preferred_news_scope = _news_scope_from_topic_description(topic.description or "")
    if "news" in platforms and not preferred_news_hosts:
        preferred_news_hosts = list(DEFAULT_MONITORING_NEWS_SOURCES)
    stable_news_mode = ("news" in platforms and len(platforms) == 1)
    vnexpress_only_mode = _is_vnexpress_only_mode(platforms, preferred_news_hosts)
    quick_news_mode = ("news" in platforms and len(platforms) > 1)
    stable_top_n = _stable_news_target_count(30, vnexpress_only_mode) if stable_news_mode else 0
    if stable_news_mode:
        candidates, selected_rss_urls = _select_rss_news_top_urls(
            topic_query=topic_seed,
            news_hosts=preferred_news_hosts,
            news_scope=preferred_news_scope,
            top_n=stable_top_n,
        )
        validated_urls = selected_rss_urls[:stable_top_n]
    else:
        candidates = _collect_platform_candidates(
            keywords,
            platforms,
            limit_per_query=4,
            topic_query=topic_seed,
            news_hosts=preferred_news_hosts,
            news_scope=preferred_news_scope,
        )
        unique_urls = _select_top_trending_urls(candidates, max_urls=30)
        if "news" in platforms:
            unique_urls = [u for u in unique_urls if _is_url_allowed_for_news_hosts(u, preferred_news_hosts)]
        validated_urls, _rejected_urls = _prevalidate_urls_by_content(
            unique_urls,
            topic_query=topic_seed,
            keywords=keywords,
            max_check=min(4, len(unique_urls)),
            timeout_seconds=5,
            fast_mode=("news" in platforms),
        )
    crawl_run = _create_crawl_run(
        db,
        user_id=current_user.id,
        topic_id=topic.id,
        trigger_type="refresh",
        candidates=candidates,
        selected_urls=validated_urls,
    )

    articles: list[dict] = []
    comments = []
    fallback_saved_count = 0
    try:
        if stable_news_mode:
            # Fast refresh: cập nhật danh sách bài ngay từ candidate, tránh request treo lâu.
            articles = _fallback_ingest_from_candidates(
                db=db,
                topic=topic,
                source="auto-monitor-refresh-fast-first",
                candidates=candidates,
                topic_query=topic_seed,
                keywords=keywords,
                min_relevance=0.45,
                limit=max(10, stable_top_n),
            )
            fallback_saved_count = len(articles)
            deep_articles, deep_comments = _run_auto_monitor_crawl(
                db=db,
                current_user=current_user,
                topic_id=topic.id,
                urls=validated_urls[:max(12, min(20, stable_top_n))],
                source="auto-monitor-refresh-deep",
                crawl_comments=True,
                comment_limit=60 if vnexpress_only_mode else 30,
                target_articles=max(10, min(20, stable_top_n)),
                max_probe_urls=max(12, min(20, stable_top_n)),
                crawl_timeout_seconds=14,
                time_budget_seconds=75,
            )
            if deep_articles:
                merged_by_url: dict[str, dict] = {}
                for item in (articles + deep_articles):
                    key = (item.get("source_url") or "").split("#reputa-topic-", 1)[0].strip()
                    if not key:
                        continue
                    prev = merged_by_url.get(key)
                    if not prev:
                        merged_by_url[key] = item
                        continue
                    prev_content = len(prev.get("content") or "")
                    cur_content = len(item.get("content") or "")
                    if cur_content > prev_content:
                        merged_by_url[key] = item
                articles = list(merged_by_url.values())[:max(10, stable_top_n)]
            comments.extend(deep_comments or [])
            added_comments = _backfill_comments_for_trending_articles(
                db=db,
                current_user=current_user,
                topic=topic,
                topic_query=topic_seed,
                keywords=keywords,
                max_articles=max(10, min(30, stable_top_n)),
                min_comments_per_article=5,
                comment_limit=60 if vnexpress_only_mode else 30,
                max_probe_articles=5,
                target_total_new_comments=80,
            )
            if added_comments:
                comments = db.query(Comment).join(NewsArticle).filter(
                    NewsArticle.topic_id == topic.id
                ).order_by(Comment.created_at.desc(), Comment.id.desc()).limit(120).all()
            _cleanup_old_topic_articles(db, topic.id, keep_limit=_topic_article_keep_limit(max(10, stable_top_n)))
        elif validated_urls:
            articles, comments = _run_auto_monitor_crawl(
                db=db,
                current_user=current_user,
                topic_id=topic.id,
                urls=validated_urls,
                source="auto-monitor-refresh",
                crawl_comments=bool(vnexpress_only_mode or not quick_news_mode),
                comment_limit=60 if vnexpress_only_mode else 30,
                target_articles=stable_top_n if stable_news_mode else 30,
                max_probe_urls=max(stable_top_n * 2, 24) if stable_news_mode else 40,
                crawl_timeout_seconds=10 if "news" in platforms else 12,
                time_budget_seconds=55,
            )
            if not articles:
                articles = _fallback_ingest_from_candidates(
                    db=db,
                    topic=topic,
                    source="auto-monitor-refresh-fallback",
                    candidates=candidates,
                    topic_query=topic_seed,
                    keywords=keywords,
                    min_relevance=0.45 if stable_news_mode else 0.3,
                    limit=8,
                )
                fallback_saved_count = len(articles)
            if not stable_news_mode and not quick_news_mode:
                seeded_from_feed = _seed_from_feed_if_underfilled(
                    db=db,
                    topic=topic,
                    topic_query=topic_seed,
                    keywords=keywords,
                    preferred_news_hosts=preferred_news_hosts,
                    news_scope=preferred_news_scope,
                    target_count=30,
                )
                fallback_saved_count += seeded_from_feed
            if vnexpress_only_mode or not quick_news_mode:
                _backfill_comments_for_trending_articles(
                    db=db,
                    current_user=current_user,
                    topic=topic,
                    topic_query=topic_seed,
                    keywords=keywords,
                    max_articles=stable_top_n if stable_news_mode else 30,
                    min_comments_per_article=10 if vnexpress_only_mode else (8 if stable_news_mode else 5),
                    comment_limit=60 if vnexpress_only_mode else 30,
                    max_probe_articles=6 if stable_news_mode else 5,
                    target_total_new_comments=180 if vnexpress_only_mode else (120 if stable_news_mode else 80),
                )
            _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
            _cleanup_old_topic_articles(
                db,
                topic.id,
                keep_limit=_topic_article_keep_limit(
                    max(int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50)), stable_top_n)
                    if vnexpress_only_mode
                    else (max(10, stable_top_n) if stable_news_mode else int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50)))
                ),
            )
        else:
            if vnexpress_only_mode or not quick_news_mode:
                seeded_from_feed = _seed_from_feed_if_underfilled(
                    db=db,
                    topic=topic,
                    topic_query=topic_seed,
                    keywords=keywords,
                    preferred_news_hosts=preferred_news_hosts,
                    news_scope=preferred_news_scope,
                    target_count=max(30, stable_top_n) if vnexpress_only_mode else 30,
                )
                fallback_saved_count += seeded_from_feed
                _backfill_comments_for_trending_articles(
                    db=db,
                    current_user=current_user,
                    topic=topic,
                    topic_query=topic_seed,
                    keywords=keywords,
                    max_articles=max(30, stable_top_n) if vnexpress_only_mode else 30,
                    min_comments_per_article=10 if vnexpress_only_mode else 5,
                    comment_limit=60 if vnexpress_only_mode else 30,
                    max_probe_articles=5,
                    target_total_new_comments=180 if vnexpress_only_mode else 80,
                )
            _cleanup_expired_topic_articles(db, topic.id, retention_days=14)
            _cleanup_old_topic_articles(
                db,
                topic.id,
                keep_limit=_topic_article_keep_limit(
                    max(int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50)), stable_top_n)
                    if vnexpress_only_mode
                    else int(getattr(settings, "TOPIC_MAX_STORED_ARTICLES", 50))
                ),
            )

        if not stable_news_mode and not quick_news_mode:
            _enforce_minimum_topic_articles(
                db=db,
                topic=topic,
                topic_query=topic_seed,
                keywords=keywords,
                preferred_news_hosts=preferred_news_hosts,
                news_scope=preferred_news_scope,
                min_count=10,
            )
        _finalize_crawl_run(
            db,
            run=crawl_run,
            success_count=len(articles),
            selected_urls=validated_urls,
            crawled_articles=articles,
            comments_count=len(comments),
            fallback_saved_count=fallback_saved_count,
        )
    except Exception as e:
        _finalize_crawl_run(
            db,
            run=crawl_run,
            success_count=0,
            selected_urls=validated_urls,
            crawled_articles=[],
            comments_count=0,
            fallback_saved_count=0,
            error_message=str(e),
        )
        raise

    comment_dicts = [
        {
            "comment_text": c.comment_text,
            "sentiment": c.sentiment,
            "username": getattr(c, "username", None),
        }
        for c in comments
    ]
    community_trend = analyze_comment_trends(comment_dicts) if comment_dicts else {
        "summary": "Đã làm mới chủ đề. Chưa có thêm bình luận mới đủ để phân tích sâu.",
        "dominant_sentiment": "neutral",
        "top_keywords": keywords[:5],
        "insight": "",
        "ratio": {"positive": 0, "neutral": 100, "negative": 0},
    }
    suggestions = _build_suggestions(topic.main_keyword, community_trend, articles, keywords)
    topic.last_auto_crawled_at = datetime.utcnow()
    db.commit()
    db.refresh(topic)

    source_results = []
    if stable_news_mode:
        for c in (candidates or [])[:stable_top_n]:
            source_results.append({
                "title": (c.get("title") or "").strip(),
                "url": (c.get("url") or "").strip(),
                "source": (c.get("host") or c.get("source_host") or "").strip(),
            })

    return MonitoringSetupOut(
        topic_id=topic.id,
        topic_name=topic.name,
        extracted_keywords=keywords,
        generated_urls=validated_urls[:stable_top_n] if stable_news_mode else validated_urls,
        source_results=source_results,
        google_news_results=source_results,
        articles_count=len(articles),
        comments_count=len(comments),
        community_trend=community_trend,
        suggestions=suggestions,
    )


def crawl_task_wrapper(payload: CrawlRunRequest, current_user_id: int, task_id: str):
    from backend.api.ws_events import send_ws_sync
    from backend.database import SessionLocal
    db = SessionLocal()
    try:
        current_user = db.query(User).filter(User.id == current_user_id).first()
        if not current_user:
            return
            
        results, comments = run_crawl(
            urls=[u.strip() for u in payload.urls if u.strip()],
            db=db,
            current_user=current_user,
            topic_id=payload.topic_id,
            source=payload.source,
            max_chars=payload.max_chars or 4000,
            crawl_comments=bool(payload.crawl_comments),
            comment_limit=payload.comment_limit or 120,
            crawl_timeout=300,
            task_id=task_id
        )
        
        comment_summary = None
        if payload.crawl_comments:
            sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
            for row in comments:
                sentiment_counts[row.sentiment] = sentiment_counts.get(row.sentiment, 0) + 1

            negative_top = sorted(
                comments,
                key=lambda x: (x.sentiment != "negative", -(x.like_count or 0)),
            )[:5]

            items = [
                {
                    "news_article_id": item.news_article_id,
                    "source": item.source,
                    "article_url": item.article_url,
                    "comment_text": item.comment_text,
                    "username": getattr(item, "username", None),
                    "like_count": item.like_count,
                    "reply_count": item.reply_count,
                    "created_at": str(item.created_at) if item.created_at else None,
                    "sentiment": item.sentiment,
                    "sentiment_score": item.sentiment_score or 0.5,
                }
                for item in comments
            ]

            total = len(comments)
            negative_ratio = (sentiment_counts.get("negative", 0) / total) if total else 0.0

            sensitive_keywords = parse_sensitive_keywords(settings.COMMENT_SENSITIVE_KEYWORDS)
            sensitive_hits = 0
            if sensitive_keywords:
                for row in comments:
                    text = (row.comment_text or "").lower()
                    if any(keyword in text for keyword in sensitive_keywords):
                        sensitive_hits += 1

            threshold = 0.3
            if payload.topic_id:
                topic = db.query(Topic).filter(
                    Topic.id == payload.topic_id,
                    Topic.user_id == current_user.id
                ).first()
                if topic and topic.negative_threshold is not None:
                    threshold = float(topic.negative_threshold)

            alert_level = "safe"
            if total > 0:
                if negative_ratio >= threshold or sensitive_hits >= 3:
                    alert_level = "alert"
                elif negative_ratio >= threshold * 0.7 or sensitive_hits > 0:
                    alert_level = "watch"

            comment_summary = {
                "total_comments": total,
                "sentiment_counts": sentiment_counts,
                "negative_top": [
                    {
                        "news_article_id": item.news_article_id,
                        "source": item.source,
                        "article_url": item.article_url,
                        "comment_text": item.comment_text,
                        "username": getattr(item, "username", None),
                        "like_count": item.like_count,
                        "reply_count": item.reply_count,
                        "created_at": str(item.created_at) if item.created_at else None,
                        "sentiment": item.sentiment,
                        "sentiment_score": item.sentiment_score or 0.5,
                    }
                    for item in negative_top
                ],
                "items": items,
                "negative_ratio": negative_ratio,
                "sensitive_hits": sensitive_hits,
                "alert_level": alert_level,
            }
            
        # --- Article summary ---
        article_summary = None
        if results:
            first = results[0]
            from backend.services.llm_service import generate_ai_summary, generate_trend_insight
            
            ai_summary_text = generate_ai_summary(first.get("title", ""), first.get("content", ""))
            fallback_summary = summarize_article_content(first.get("title", ""), first.get("content", ""))
            
            article_summary = {
                "title": first.get("title", ""),
                "source": first.get("source", ""),
                "source_url": first.get("source_url", ""),
                "summary": ai_summary_text or fallback_summary,
                "sentiment": first.get("sentiment", "neutral"),
                "is_ai_generated": bool(ai_summary_text),
            }
            # If multiple URLs were crawled, combine titles
            if len(results) > 1:
                all_titles = [r.get("title", "") for r in results if r.get("title")]
                article_summary["multi_titles"] = all_titles

        # --- Comment trend analysis ---
        comment_trend = None
        if payload.crawl_comments and comments:
            # Convert Comment ORM objects to dicts for trend analysis
            comment_dicts = [
                {
                    "comment_text": c.comment_text,
                    "sentiment": c.sentiment,
                    "username": getattr(c, "username", None),
                }
                for c in comments
            ]
            comment_trend = analyze_comment_trends(comment_dicts)
            
            # Upgrade summary text using LLM if available
            all_comments_text = " \\n ".join(c.comment_text for c in comments if c.comment_text)
            ai_insight_text = generate_trend_insight(all_comments_text)
            if ai_insight_text:
                comment_trend["summary"] = ai_insight_text
                comment_trend["is_ai_generated"] = True
            else:
                comment_trend["is_ai_generated"] = False

        # Emit final result via websocket
        send_ws_sync(current_user_id, {
            "type": "CRAWL_RESULT",
            "task_id": task_id,
            "data": {
                "articles": results,
                "comments": comment_summary,
                "article_summary": article_summary,
                "comment_trend": comment_trend,
            }
        })
    except Exception as e:
        print(f"Crawl task runtime error: {e}")
        send_ws_sync(current_user_id, {
            "type": "CRAWL_ERROR",
            "task_id": task_id,
            "error": str(e)
        })
    finally:
        db.close()


@router.post("/run", response_model=CrawlRunResponseOut)
async def crawl_run(
    payload: CrawlRunRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
):
    """
    Crawl danh sách URL theo chủ đề giám sát, lọc keyword và phân tích AI bằng Background Tasks.
    """
    if not payload.urls:
        raise HTTPException(status_code=400, detail="Danh sách URL rỗng")
    if len(payload.urls) > 30:
        raise HTTPException(status_code=400, detail="Giới hạn tối đa 30 URL")
        
    task_id = str(uuid4())
    background_tasks.add_task(crawl_task_wrapper, payload, current_user.id, task_id)
    
    return {"task_id": task_id, "status": "running", "articles": [], "comments": None}


def _get_or_create_default_topic(db: Session, current_user: User) -> Topic:
    topic = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True,
        Topic.name == "Dư luận chung"
    ).first()
    if topic:
        return topic
    topic = Topic(
        user_id=current_user.id,
        name="Dư luận chung",
        main_keyword="du luan",
        related_keywords=json.dumps([], ensure_ascii=False),
        exclude_keywords=json.dumps([], ensure_ascii=False),
        category="Chung",
        description="Thu thập và phân tích dư luận tổng hợp (không lọc theo chủ đề)."
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def _markdown_to_text(markdown: str) -> str:
    cleaned = re.sub(r"```.*?```", " ", markdown, flags=re.DOTALL)
    cleaned = re.sub(r"!\[[^\]]*\]\([^\)]*\)", " ", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", cleaned)
    cleaned = cleaned.replace("#", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _shopee_extract_ids(url: str) -> tuple[str, str] | tuple[None, None]:
    match = re.search(r"/product/(\d+)/(\d+)", url)
    if match:
        return match.group(1), match.group(2)
    match = re.search(r"i\.(\d+)\.(\d+)", url)
    if match:
        return match.group(1), match.group(2)
    match = re.search(r"shopid=(\d+).*?itemid=(\d+)", url)
    if match:
        return match.group(1), match.group(2)
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=10,
            allow_redirects=True,
        )
        final_url = resp.url or ""
        match = re.search(r"/product/(\d+)/(\d+)", final_url)
        if match:
            return match.group(1), match.group(2)
        match = re.search(r"i\.(\d+)\.(\d+)", final_url)
        if match:
            return match.group(1), match.group(2)
        match = re.search(r"shopid=(\d+).*?itemid=(\d+)", final_url)
        if match:
            return match.group(1), match.group(2)
    except Exception:
        pass
    return None, None


def _shopee_fetch_reviews(url: str, limit: int = 20) -> tuple[str, str]:
    shop_id, item_id = _shopee_extract_ids(url)
    if not shop_id or not item_id:
        return "", ""

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": url,
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
    }
    try:
        item_resp = requests.get(
            "https://shopee.vn/api/v4/item/get",
            params={"itemid": item_id, "shopid": shop_id},
            headers=headers,
            timeout=15,
        )
        item_resp.raise_for_status()
        item_name = (item_resp.json().get("data") or {}).get("name") or ""
    except Exception:
        item_name = ""

    def _load_ratings(endpoint: str) -> list[dict]:
        try:
            resp = requests.get(
                endpoint,
                params={
                    "itemid": item_id,
                    "shopid": shop_id,
                    "offset": 0,
                    "limit": limit,
                    "filter": 0,
                    "type": 0,
                },
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            payload = resp.json() or {}
        except Exception:
            return []
        data = payload.get("data")
        if isinstance(data, dict):
            return data.get("ratings") or data.get("items") or []
        if isinstance(data, list):
            return data
        return []

    ratings = _load_ratings("https://shopee.vn/api/v4/item/get_ratings")
    if not ratings:
        ratings = _load_ratings("https://shopee.vn/api/v2/item/get_ratings")

    comments: list[str] = []
    for rating in ratings:
        comment = (rating.get("comment") or "").strip()
        if comment:
            comments.append(comment)
            continue
        stars = rating.get("rating_star") or rating.get("rating")
        if stars:
            comments.append(f"Đánh giá {stars} sao.")

    if not comments:
        return item_name, ""
    return item_name, " ".join(comments)


def _shopee_fetch_review_items(url: str, limit: int = 10) -> tuple[str, list[dict]]:
    shop_id, item_id = _shopee_extract_ids(url)
    if not shop_id or not item_id:
        return "", []

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": url,
        "Accept": "application/json, text/plain, */*",
        "X-Requested-With": "XMLHttpRequest",
        "X-API-SOURCE": "pc",
        "X-Shopee-Language": "vi",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    session = requests.Session()

    try:
        item_resp = session.get(
            "https://shopee.vn/api/v4/item/get",
            params={"itemid": item_id, "shopid": shop_id},
            headers=headers,
            timeout=15,
        )
        item_resp.raise_for_status()
        item_name = (item_resp.json().get("data") or {}).get("name") or ""
    except Exception:
        item_name = ""

    def _load_ratings(endpoint: str, extra_params: dict | None = None) -> list[dict]:
        params = {
            "itemid": item_id,
            "shopid": shop_id,
            "offset": 0,
            "limit": limit,
            "filter": 0,
            "type": 0,
            "flag": 1,
            "sort_by": "review_from",
        }
        if extra_params:
            params.update(extra_params)
        try:
            resp = session.get(
                endpoint,
                params=params,
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            payload = resp.json() or {}
        except Exception:
            return []
        data = payload.get("data")
        if isinstance(data, dict):
            return data.get("ratings") or data.get("items") or []
        if isinstance(data, list):
            return data
        return []

    ratings = _load_ratings("https://shopee.vn/api/v4/item/get_ratings")
    if not ratings:
        ratings = _load_ratings("https://shopee.vn/api/v2/item/get_ratings")
    if not ratings:
        ratings = _load_ratings("https://shopee.vn/api/v4/item/get_ratings", {"filter": 0, "type": 0, "offset": 0})

    results: list[dict] = []
    for rating in ratings:
        comment = (rating.get("comment") or "").strip()
        username = (
            rating.get("author_username")
            or rating.get("author")
            or rating.get("username")
            or rating.get("user_name")
            or "Ẩn danh"
        )
        rating_star = rating.get("rating_star") or rating.get("rating")
        if not comment:
            if rating_star:
                comment = f"Đánh giá {rating_star} sao."
            else:
                comment = "Đánh giá không có nội dung."
        results.append(
            {
                "username": str(username),
                "comment": comment,
                "rating_star": int(rating_star) if rating_star else None,
            }
        )
        if len(results) >= limit:
            break

    return item_name, results


REVIEW_KEYWORDS = [
    "đánh giá",
    "nhận xét",
    "bình luận",
    "review",
    "rating",
    "sao",
    "hài lòng",
    "không hài lòng",
    "tệ",
    "tốt",
    "ổn",
    "chất lượng",
    "giá",
    "đóng gói",
    "giao hàng",
    "shop",
    "đúng mô tả",
    "giống hình",
    "đáng tiền",
    "khuyên mua",
]

NAV_KEYWORDS = [
    "kênh người bán",
    "trở thành người bán",
    "tải ứng dụng",
    "đăng ký",
    "đăng nhập",
    "thông báo",
    "hỗ trợ",
    "tiếng việt",
    "giỏ hàng",
    "danh mục",
    "trang chủ",
    "shopee",
    "tiki",
    "lazada",
]


def _clean_markdown_line(line: str) -> str:
    cleaned = re.sub(r"!\[[^\]]*\]\([^\)]*\)", " ", line)
    cleaned = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", cleaned)
    cleaned = cleaned.replace("#", " ")
    cleaned = re.sub(r"[`*_>]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_review_text(markdown: str) -> str:
    candidates = []
    for raw in markdown.splitlines():
        if not raw.strip():
            continue
        line = _clean_markdown_line(raw)
        if not line or len(line) < 12:
            continue
        lower = line.lower()
        if any(keyword in lower for keyword in NAV_KEYWORDS):
            continue
        if any(keyword in lower for keyword in REVIEW_KEYWORDS):
            candidates.append(line)
    if not candidates:
        return ""
    seen = set()
    unique = []
    for line in candidates:
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(line)
    return " ".join(unique)


def _title_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc
        return host or url
    except Exception:
        return url


def _title_from_markdown(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            return title or fallback
    return fallback


@router.post("/ecommerce", response_model=list[CrawlResultOut])
async def crawl_ecommerce(
    payload: CrawlEcomRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Mock crawl: tạo dữ liệu giả từ keyword và chạy sentiment.
    Lưu lịch sử phân tích để dùng cho dashboard.
    """
    if payload.limit < 1 or payload.limit > 20:
        raise HTTPException(status_code=400, detail="limit phải từ 1-20")

    results: list[CrawlResultOut] = []
    histories: list[AnalysisHistory] = []

    sources = {
        "shopee": "Shopee",
        "tiki": "Tiki",
        "lazada": "Lazada",
    }
    source_name = sources.get(payload.source.lower(), payload.source)

    topic = None
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)

    for i in range(payload.limit):
        title = f"{payload.keyword} - sản phẩm {i+1}"
        content = f"Đánh giá {payload.keyword} #{i+1} từ {source_name}. Chất lượng {random.choice(['tốt', 'ổn', 'kém'])}."
        if apply_rules and topic:
            related = json.loads(topic.related_keywords) if topic.related_keywords else []
            exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
            matched, _ = match_topic(
                text=f"{title}. {content}",
                main_keyword=topic.main_keyword,
                related_keywords=related,
                exclude_keywords=exclude,
            )
            if not matched:
                continue
        sentiment_data = await analyze_sentiment_async(content or title)
        source_url = f"mock://{payload.keyword}/{uuid4()}"
        if topic:
            exists = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
            if not exists:
                article = NewsArticle(
                    topic_id=topic.id,
                    title=title,
                    content=content,
                    summary=content[:280],
                    source=source_name,
                    source_url=source_url,
                    sentiment=sentiment_data.get("label", "neutral"),
                    sentiment_score=sentiment_data.get("score", 0.5),
                )
                db.add(article)
        history = AnalysisHistory(
            user_id=current_user.id,
            title=title,
            content=content,
            input_text=f"{title}. {content}",
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
        )
        histories.append(history)
        results.append(CrawlResultOut(
            title=title,
            content=content,
            source=source_name,
            source_url=source_url,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
            saved=True,
        ))

    if histories:
        db.add_all(histories)
        db.commit()
    return results


@router.post("/url", response_model=list[CrawlResultOut])
async def crawl_url_comments(
    payload: CrawlUrlRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Crawl bình luận từ URL (HTML tĩnh). Có thể truyền CSS selector để lấy đúng vùng comment.
    Lưu lịch sử phân tích để dùng cho dashboard.
    """
    if payload.limit < 1 or payload.limit > 50:
        raise HTTPException(status_code=400, detail="limit phải từ 1-50")
    if not payload.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL không hợp lệ")

    try:
        resp = requests.get(payload.url, timeout=15)
        resp.raise_for_status()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể tải URL: {exc}")

    soup = BeautifulSoup(resp.text, "html.parser")
    if payload.selector:
        elements = soup.select(payload.selector)
    else:
        elements = soup.find_all("p")

    comments = []
    for el in elements:
        text = " ".join(el.get_text(" ", strip=True).split())
        if text:
            comments.append(text)
        if len(comments) >= payload.limit:
            break

    if not comments:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận. Hãy thử selector khác.")

    source_name = payload.source or payload.url
    results: list[CrawlResultOut] = []
    histories: list[AnalysisHistory] = []
    seen = set()
    topic = None
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        related = json.loads(topic.related_keywords) if topic.related_keywords else []
        exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)
        related = exclude = []

    for idx, content in enumerate(comments, start=1):
        key = " ".join(content.lower().split())
        if key in seen:
            continue
        seen.add(key)
        title = f"Comment #{idx}"
        if apply_rules and topic:
            matched, _ = match_topic(
                text=content,
                main_keyword=topic.main_keyword,
                related_keywords=related,
                exclude_keywords=exclude,
            )
            if not matched:
                continue
        sentiment_data = await analyze_sentiment_async(content)
        source_url = f"{payload.url}#comment-{idx}"
        if topic:
            exists = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
            if not exists:
                article = NewsArticle(
                    topic_id=topic.id,
                    title=title,
                    content=content,
                    summary=content[:280],
                    source=source_name,
                    source_url=source_url,
                    sentiment=sentiment_data.get("label", "neutral"),
                    sentiment_score=sentiment_data.get("score", 0.5),
                )
                db.add(article)
        histories.append(AnalysisHistory(
            user_id=current_user.id,
            title=title,
            content=content,
            input_text=content,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
        ))
        results.append(CrawlResultOut(
            title=title,
            content=content,
            source=source_name,
            source_url=source_url,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
            saved=True,
        ))

    db.add_all(histories)
    db.commit()
    return results


@router.post("/crawl4ai/url", response_model=CrawlResultOut)
async def crawl4ai_url_article(
    payload: Crawl4aiUrlRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Crawl bài báo bằng Crawl4AI (phù hợp HTML động) và chạy sentiment.
    """
    if not payload.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL không hợp lệ")

    _u = payload.url.strip()
    if "facebook.com" in _u.lower() or "fb.com" in _u.lower():
        _u = expand_facebook_share_url(_u)

    try:
        data = crawl4ai_url(_u)
    except Crawl4aiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    markdown = (data.get("markdown") or "").strip()
    no_reviews = False
    if not markdown:
        if payload.extract_reviews and "shopee.vn" in payload.url:
            shopee_title, shopee_reviews = _shopee_fetch_reviews(payload.url)
            if not shopee_reviews:
                no_reviews = True
                markdown = f"{shopee_title or 'Shopee'} - Không có bình luận."
            else:
                markdown = shopee_reviews
                if shopee_title:
                    data["title"] = shopee_title
        else:
            raise HTTPException(status_code=404, detail="Không tìm thấy nội dung từ Crawl4AI.")

    fallback_title = _title_from_url(payload.url)
    title = data.get("title") or _title_from_markdown(markdown, fallback_title)
    content_text = _markdown_to_text(markdown)
    if payload.extract_reviews:
        review_text = _extract_review_text(markdown)
        if review_text:
            content_text = review_text
        elif "shopee.vn" in payload.url and not no_reviews:
            shopee_title, shopee_reviews = _shopee_fetch_reviews(payload.url)
            if shopee_reviews:
                content_text = shopee_reviews
                if shopee_title:
                    title = shopee_title
    if payload.max_chars and payload.max_chars > 0:
        content_text = content_text[:payload.max_chars]

    topic = None
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        related = json.loads(topic.related_keywords) if topic.related_keywords else []
        exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)
        related = exclude = []

    if apply_rules and topic:
        matched, _ = match_topic(
            text=f"{title}. {content_text}",
            main_keyword=topic.main_keyword,
            related_keywords=related,
            exclude_keywords=exclude,
        )
        if not matched:
            raise HTTPException(status_code=404, detail="Nội dung không khớp quy tắc chủ đề.")

    sentiment_data = await analyze_sentiment_async(content_text or title)
    source_name = payload.source or fallback_title
    source_url = payload.url
    if topic:
        exists = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
        if not exists:
            content_to_store = content_text if payload.extract_reviews else markdown
            article = NewsArticle(
                topic_id=topic.id,
                title=title,
                content=content_to_store,
                summary=content_text[:280],
                source=source_name,
                source_url=source_url,
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
            )
            db.add(article)

    history = AnalysisHistory(
        user_id=current_user.id,
        title=title,
        content=content_text,
        input_text=f"{title}. {content_text}",
        sentiment=sentiment_data.get("label", "neutral"),
        sentiment_score=sentiment_data.get("score", 0.5),
    )
    db.add(history)
    db.commit()

    content_to_store = content_text if payload.extract_reviews else markdown
    return CrawlResultOut(
        title=title,
        content=content_to_store,
        source=source_name,
        source_url=source_url,
        sentiment=sentiment_data.get("label", "neutral"),
        sentiment_score=sentiment_data.get("score", 0.5),
        saved=True,
    )


@router.post("/crawl4ai/reviews", response_model=list[CrawlReviewOut])
async def crawl4ai_reviews(
    payload: CrawlReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Crawl bình luận sản phẩm (Shopee) và phân tích sentiment từng bình luận.
    """
    if not payload.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL không hợp lệ")
    if "shopee.vn" not in payload.url:
        raise HTTPException(status_code=400, detail="Hiện chỉ hỗ trợ bình luận Shopee")
    if payload.limit < 1 or payload.limit > 50:
        raise HTTPException(status_code=400, detail="limit phải từ 1-50")

    title, reviews = _shopee_fetch_review_items(payload.url, limit=payload.limit)
    if not reviews:
        return []

    topic = None
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        related = json.loads(topic.related_keywords) if topic.related_keywords else []
        exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)
        related = exclude = []

    results: list[CrawlReviewOut] = []
    histories: list[AnalysisHistory] = []
    source_name = payload.source or "Shopee"

    for idx, review in enumerate(reviews, start=1):
        comment = review["comment"]
        if apply_rules and topic:
            matched, _ = match_topic(
                text=comment,
                main_keyword=topic.main_keyword,
                related_keywords=related,
                exclude_keywords=exclude,
            )
            if not matched:
                continue
        sentiment_data = await analyze_sentiment_async(comment)
        source_url = f"{payload.url}#review-{idx}"
        if topic:
            exists = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
            if not exists:
                article = NewsArticle(
                    topic_id=topic.id,
                    title=title or f"Shopee Review {idx}",
                    content=comment,
                    summary=comment[:280],
                    source=source_name,
                    source_url=source_url,
                    sentiment=sentiment_data.get("label", "neutral"),
                    sentiment_score=sentiment_data.get("score", 0.5),
                )
                db.add(article)
        histories.append(AnalysisHistory(
            user_id=current_user.id,
            title=title or f"Shopee Review {idx}",
            content=comment,
            input_text=comment,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
        ))
        results.append(CrawlReviewOut(
            title=title or "Shopee",
            username=review["username"],
            comment=comment,
            rating_star=review.get("rating_star"),
            source=source_name,
            source_url=source_url,
            sentiment=sentiment_data.get("label", "neutral"),
            sentiment_score=sentiment_data.get("score", 0.5),
            saved=True,
        ))

    if histories:
        db.add_all(histories)
        db.commit()

    return results


@router.post("/rss", response_model=list[CrawlResultOut])
async def crawl_rss(
    payload: CrawlRssRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Crawl RSS feeds, classify sentiment, and save as NewsArticle.
    """
    topic = None
    topics = []
    apply_rules = False
    if payload.topic_id:
        topic = db.query(Topic).filter(
            Topic.id == payload.topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")
        topics = [topic]
        apply_rules = True
    else:
        topic = _get_or_create_default_topic(db, current_user)
        topics = [topic]

    feed = feedparser.parse(payload.feed_url)
    if not feed.entries:
        raise HTTPException(status_code=404, detail="Không tìm thấy dữ liệu từ RSS")

    results: list[CrawlResultOut] = []
    saved = 0
    for entry in feed.entries[: payload.limit]:
        title = entry.get("title", "").strip()
        summary = entry.get("summary", "").strip()
        link = entry.get("link", "").strip()
        content = summary or title
        if not content:
            continue
        # Dedup by source_url across topics
        if link and db.query(NewsArticle).filter(NewsArticle.source_url == link).first():
            continue

        source_name = payload.source or "rss"
        sentiment_data = await analyze_sentiment_async(content or title)

        for t in topics:
            if apply_rules:
                related = json.loads(t.related_keywords) if t.related_keywords else []
                exclude = json.loads(t.exclude_keywords) if t.exclude_keywords else []
                matched, _ = match_topic(
                    text=f"{title}. {content}",
                    main_keyword=t.main_keyword,
                    related_keywords=related,
                    exclude_keywords=exclude,
                )
                if not matched:
                    continue

            article = NewsArticle(
                topic_id=t.id,
                title=title or "RSS Article",
                content=content,
                summary=(summary or content)[:280] if content else None,
                source=source_name,
                source_url=link or f"rss://{t.id}/{saved}",
                author=entry.get("author"),
                published_date=None,
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
            )
            db.add(article)
            saved += 1
            results.append(CrawlResultOut(
                title=article.title,
                content=article.content or "",
                source=article.source,
                source_url=article.source_url,
                sentiment=article.sentiment,
                sentiment_score=article.sentiment_score or 0.5,
                saved=True,
            ))

    if saved:
        db.commit()

    return results
