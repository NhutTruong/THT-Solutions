from __future__ import annotations

import json
from datetime import datetime
from typing import Iterable, Optional
from urllib.parse import urlparse
from uuid import uuid4

import requests
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from backend.models import Topic, NewsArticle, User, Comment
from backend.config import settings
from backend.utils.ai_service import analyze_sentiment
from backend.utils.crawl4ai_runner import (
    crawl4ai_url,
    Crawl4aiError,
    expand_facebook_share_url,
    crawl_facebook_mobile,
)
from backend.utils.text_processing import (
    normalize_unicode,
    clean_article_text,
    clean_facebook_article_text,
    markdown_to_text,
    content_hash,
    extract_keywords,
    extract_negative_sentences,
    split_sentences,
    parse_sensitive_keywords,
)
from backend.services.comment_service import (
    crawl_tuoitre_comments,
    crawl_vnexpress_comments,
    crawl_dantri_comments,
    crawl_thanhnien_comments,
    crawl_facebook_comments,
    build_comment_hash,
)
from backend.services.social_adapter_service import (
    detect_social_platform,
    extract_social_comments_from_markdown,
)
from backend.utils.topic_rules import _normalize as _topic_normalize  # type: ignore
from backend.utils.topic_rules import _match_logic as _topic_match  # type: ignore
from backend.services.ml_service import ml_service
from backend.utils.topic_relevance_gate import evaluate_article_topic_fit, relevance_meta_json


def _articles_today_for_host(db: Session, topic_id: int, host: str) -> int:
    """Giới hạn số bài mới theo từng domain/ngày/chủ đề (tránh spam một báo)."""
    if not host:
        return 0
    start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(func.count(NewsArticle.id))
        .filter(
            NewsArticle.topic_id == topic_id,
            NewsArticle.created_at >= start,
            NewsArticle.source_url.like(f"%{host}%"),
        )
        .scalar()
        or 0
    )


def _source_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc or url
        return host.replace("www.", "")
    except Exception:
        return url


def _looks_like_news_url(url: str) -> bool:
    lower = (url or "").lower()
    if not lower.startswith(("http://", "https://")):
        return False
    social_markers = (
        "facebook.com", "fb.com", "youtube.com", "youtu.be",
        "tiktok.com", "instagram.com", "x.com", "twitter.com",
    )
    return not any(m in lower for m in social_markers)


def _auto_monitor_tuoitre_host(url: str) -> bool:
    """Giám sát báo tự động chỉ dùng tuoitre.vn — quick HTML trước Crawl4AI khớp flow Phân tích URL."""
    try:
        h = (urlparse(url).netloc or "").lower().replace("www.", "")
    except Exception:
        return False
    return h == "tuoitre.vn" or h.endswith(".tuoitre.vn")


def _quick_extract_news_article(url: str, timeout: int = 8) -> tuple[str, str]:
    """
    Fast fallback for news pages when Crawl4AI fails.
    Returns (title, content_text) with minimal cleaning.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
        ),
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }
    resp = requests.get(url, headers=headers, timeout=max(4, int(timeout)))
    resp.raise_for_status()
    html = resp.text or ""
    if len(html) < 400:
        return "", ""

    soup = BeautifulSoup(html, "html.parser")
    title = ""
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = (og_title.get("content") or "").strip()
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()

    nodes = soup.select("article p")
    if not nodes:
        nodes = soup.select("main p")
    if not nodes:
        nodes = soup.select("p")
    parts: list[str] = []
    for p in nodes:
        txt = normalize_unicode((p.get_text(" ", strip=True) or "").strip())
        if len(txt) < 35:
            continue
        parts.append(txt)
        if len(parts) >= 28:
            break

    content_text = " ".join(parts).strip()
    if len(content_text) > 9000:
        content_text = content_text[:9000]
    return title, content_text


def _match_topic_relaxed(
    text: str,
    main_keyword: str,
    related_keywords: Iterable[str] | None,
    exclude_keywords: Iterable[str] | None,
) -> tuple[bool, list[str]]:
    clean = _topic_normalize(text)
    matched: list[str] = []

    main_ok = bool(main_keyword and _topic_match(clean, main_keyword))
    related_ok = False
    if related_keywords:
        for kw in related_keywords:
            if kw and _topic_match(clean, kw):
                related_ok = True
                matched.append(kw)
                break

    if not (main_ok or related_ok):
        return False, matched

    if main_ok:
        matched.insert(0, main_keyword)

    if exclude_keywords:
        for kw in exclude_keywords:
            if kw and _topic_match(clean, kw):
                return False, matched

    return True, matched


def _extract_title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            return title or fallback
    return fallback


def _highlight_sentences(text: str, sentiment: str, limit: int = 2) -> list[str]:
    """
    Chọn 1-2 câu tiêu biểu theo sắc thái cảm xúc.
    """
    sentences = split_sentences(text)[:12]
    if not sentences:
        return []
    scored: list[tuple[float, str]] = []
    for sentence in sentences:
        result = analyze_sentiment(sentence)
        label = result.get("label", "neutral")
        score = float(result.get("score", 0.0))
        if sentiment == "neutral":
            if label == "neutral":
                scored.append((score, sentence))
        else:
            if label == sentiment:
                scored.append((score, sentence))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:limit]]


def _clean_markdown_to_text(text: str) -> str:
    """
    Làm sạch markdown thành văn bản thuần:
    - Xóa link dạng [](url) hoàn toàn
    - Chuyển [text](url) thành 'text'
    - Xóa URL thô
    - Xóa ký tự markdown còn sót (#, *, >, `)
    - Giữ nguyên xuống dòng để phần lọc noise theo dòng hoạt động đúng
    """
    import re
    # Xóa link ảnh/rỗng: [](url) hoặc ![]()
    text = re.sub(r'!?\[\s*\]\([^)]*\)', '', text)
    # Chuyển [text](url) -> text
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    # Xóa URL thô còn sót
    text = re.sub(r'https?://\S+', '', text)
    # Xóa ký tự markdown
    text = re.sub(r'[#*_>`]', ' ', text)
    # Chuẩn hóa khoảng trắng TRONG MỖI DÒNG (giữ newline)
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    return '\n'.join(lines)




# Danh sách "tiếng ồn" từ UI Facebook - phải khớp toàn bộ dòng (không phải substring)
_NOISE_EXACT = {
    "log in", "login", "forgotten account", "forgotten password",
    "sign up", "sign in", "create account", "create new account",
    "see more", "view more", "load more", "show more",
    "like", "comment", "share", "follow", "send",
    "reply", "reactions",
    "verified account", "sponsored", "advertisement",
    "privacy policy", "terms of service", "cookie policy",
    "all rights reserved", "public", "friends", "only me",
    "messenger", "facebook", "instagram", "threads",
}

# Các tiền tố noise cần loại bỏ (dòng BẮT ĐẦU bằng chuỗi này)
_NOISE_PREFIXES = (
    "shared with", "log in", "login", "sign ", "create ", "forgotten",
)

# Cụm từ đặc trưng của metadata Facebook trong body line
_NOISE_CONTAINS = (
    "verified account",
    "shared with public",
    "shared with friends",
    "· shared with",
    "entertainment's post",
    "like comment share",
    "comment share follow",
)


def _is_noise_line(line: str) -> bool:
    """
    Trả về True nếu dòng là UI noise, không phải nội dung thực.
    Chỉ loại bỏ nếu TOÀN BỘ dòng khớp với noise hoặc là dòng navigation.
    """
    import re
    stripped = line.strip()
    lower = stripped.lower()

    # Dòng quá ngắn
    if len(stripped) < 8:
        return True
    # Dòng chỉ là URL
    if re.match(r'^https?://\S+$', lower):
        return True
    # Khớp chính xác toàn bộ dòng với noise
    if lower in _NOISE_EXACT:
        return True
    # Dòng bắt đầu bằng noise prefix
    if any(lower.startswith(p) for p in _NOISE_PREFIXES):
        return True
    # Dòng chứa cụm Facebook metadata đặc trưng
    if any(p in lower for p in _NOISE_CONTAINS):
        return True
    # Dòng toàn ký tự đặc biệt hoặc số
    if re.match(r'^[\W\d\s]+$', stripped):
        return True
    # Dòng chứa nhiều cụm noise navigation (kiểu nav bar ghép)
    nav_hits = sum(1 for n in ("log in", "login", "forgotten", "sign up", "sign in", "create account") if n in lower)
    if nav_hits >= 2:
        return True
    return False






def summarize_article_content(title: str, content: str) -> str:
    """
    Tóm tắt nội dung bài viết thành 2-3 câu chính, sạch link và noise.
    Hoạt động tốt với cả bài báo thông thường lẫn bài viết Facebook.
    """
    if not content:
        return title or "Không có nội dung để tóm tắt."

    # Bước 1: Làm sạch markdown (bỏ link, URL, ký tự đặc biệt)
    clean_content = _clean_markdown_to_text(content)

    # Bước 2: Lọc từng dòng - bỏ các dòng noise trước khi tách câu
    filtered_lines = [
        line.strip()
        for line in clean_content.splitlines()
        if line.strip() and not _is_noise_line(line)
    ]
    clean_content = " ".join(filtered_lines)

    if not clean_content.strip():
        # Fallback nếu toàn bộ bị lọc sạch
        return title or "Không thể tóm tắt nội dung."

    # Bước 3: Tách câu
    sentences = split_sentences(clean_content)

    # Bước 4: Lọc câu có nghĩa (>= 30 ký tự, không phải noise)
    candidates = [
        s.strip() for s in sentences
        if len(s.strip()) >= 30 and not _is_noise_line(s)
    ]

    if not candidates:
        fallback = clean_content[:400].strip()
        return (fallback + "...") if len(clean_content) > 400 else fallback

    # Bước 5: Lấy 3 câu dài nhất trong 5 câu đầu (giữ thứ tự tự nhiên)
    top5 = candidates[:5]
    selected = sorted(top5, key=lambda s: len(s), reverse=True)[:3]
    order = {s: i for i, s in enumerate(candidates)}
    selected.sort(key=lambda s: order.get(s, 99))

    return " ".join(selected)






def analyze_comment_trends(comments: list[dict]) -> dict:
    """
    Phân tích xu hướng bình luận và trả về tóm tắt chi tiết dạng text.
    Bao gồm: tỷ lệ cảm xúc, chủ đề nổi bật, nhận định chung.
    """
    if not comments:
        return {
            "summary": "Chưa có bình luận để phân tích xu hướng.",
            "dominant_sentiment": "neutral",
            "top_keywords": [],
            "insight": "",
        }

    total = len(comments)
    pos = sum(1 for c in comments if c.get("sentiment") == "positive")
    neg = sum(1 for c in comments if c.get("sentiment") == "negative")
    neu = total - pos - neg
    
    neg_ratio = round(neg / total * 100)
    pos_ratio = round(pos / total * 100)
    neu_ratio = 100 - neg_ratio - pos_ratio

    # Xác định cảm xúc chủ đạo
    if neg > pos and neg > neu:
        dominant = "negative"
    elif pos > neg and pos > neu:
        dominant = "positive"
    else:
        dominant = "neutral"

    # Trích xuất từ khóa nổi bật từ toàn bộ bình luận
    all_comment_text = " ".join(c.get("comment_text", "") for c in comments if c.get("comment_text"))
    top_keywords = extract_keywords(all_comment_text, limit=8) if all_comment_text else []

    # Tạo nhận định xu hướng tự động
    if dominant == "negative" and neg_ratio >= 60:
        trend_text = (
            f"Phần lớn bình luận ({neg_ratio}%) thể hiện phản ứng tiêu cực. "
            "Dư luận đang có dấu hiệu bức xúc hoặc phản đối rõ rệt. "
            "Đây là tín hiệu rủi ro truyền thông cần được theo dõi và xử lý sớm."
        )
    elif dominant == "negative":
        trend_text = (
            f"Bình luận có xu hướng tiêu cực ({neg_ratio}%), tuy không chiếm đa số nhưng đáng chú ý. "
            f"Số bình luận tích cực chiếm {pos_ratio}%, trung lập {neu_ratio}%. "
            "Cần theo dõi thêm để đánh giá xu hướng lâu dài."
        )
    elif dominant == "positive" and pos_ratio >= 60:
        trend_text = (
            f"Dư luận phản ứng tích cực ({pos_ratio}% bình luận tích cực). "
            "Nội dung bài viết nhận được sự đồng thuận và ủng hộ từ cộng đồng. "
            "Đây là tín hiệu tốt cho hình ảnh thương hiệu."
        )
    elif dominant == "positive":
        trend_text = (
            f"Dư luận nghiêng về tích cực ({pos_ratio}%), với {neg_ratio}% bình luận tiêu cực và {neu_ratio}% trung lập. "
            "Phản ứng cộng đồng nhìn chung ổn định và không có dấu hiệu rủi ro."
        )
    else:
        trend_text = (
            f"Dư luận tương đối trung lập: {pos_ratio}% tích cực, {neu_ratio}% trung lập, {neg_ratio}% tiêu cực. "
            "Chưa ghi nhận xu hướng rõ ràng, mức độ rủi ro thấp."
        )

    # Thêm thông tin về từ khóa nổi bật trong bình luận
    if top_keywords:
        keyword_list = ", ".join(top_keywords[:5])
        insight = f"Người dùng đang thảo luận chủ yếu về: {keyword_list}."
    else:
        insight = ""

    return {
        "summary": trend_text,
        "dominant_sentiment": dominant,
        "top_keywords": top_keywords,
        "insight": insight,
        "ratio": {"positive": pos_ratio, "neutral": neu_ratio, "negative": neg_ratio},
    }




from backend.api.ws_events import send_ws_sync

def run_crawl(
    urls: list[str],
    db: Session,
    current_user: User,
    topic_id: Optional[int] = None,
    source: Optional[str] = None,
    max_chars: int = 4000,
    crawl_comments: bool = False,
    comment_limit: int = 120,
    crawl_timeout: int = 90,
    task_id: str = None,
) -> tuple[list[dict], list[dict]]:
    topics: list[Topic] = []
    if topic_id:
        topic = db.query(Topic).filter(
            Topic.id == topic_id,
            Topic.user_id == current_user.id
        ).first()
        if not topic:
            raise ValueError("Không tìm thấy chủ đề")
        topics = [topic]
    else:
        topics = db.query(Topic).filter(
            Topic.user_id == current_user.id,
            Topic.is_active == True
        ).all()

    results: list[dict] = []
    collected_comments: list[Comment] = []
    total_urls = len(urls)

    for i, url in enumerate(urls):
        if task_id:
            send_ws_sync(current_user.id, {
                "type": "CRAWL_PROGRESS",
                "task_id": task_id,
                "progress": int((i / total_urls) * 100),
                "url": url,
            })

        if not url.startswith(("http://", "https://")):
            continue
        crawl_url = url.strip()
        ul = crawl_url.lower()
        if "facebook.com" in ul or "fb.com" in ul:
            crawl_url = expand_facebook_share_url(crawl_url)
        ul = crawl_url.lower()
        data = None
        markdown = ""
        fallback_title = _source_from_url(url)
        title = fallback_title
        content_text = ""
        used_quick = False
        sl = (source or "").lower()
        try_quick_first = (
            ("auto-monitor" in sl or "auto-pilot" in sl)
            and _looks_like_news_url(crawl_url)
            and _auto_monitor_tuoitre_host(crawl_url)
            and "facebook.com" not in ul
            and "fb.com" not in ul
        )
        if try_quick_first:
            try:
                q_title, q_content = _quick_extract_news_article(
                    crawl_url,
                    timeout=min(6, max(4, int(crawl_timeout) - 1)),
                )
                q_body = (q_content or "").strip()
                if len(q_body) >= 360:
                    ct = clean_article_text(
                        q_content,
                        strip_social_noise=True,
                        preserve_paragraphs=False,
                    )
                    if len((ct or "").strip()) >= 200:
                        used_quick = True
                        title = (q_title or "").strip() or fallback_title
                        content_text = ct
                        data = {"title": title}
                        markdown = ""
            except Exception:
                used_quick = False

        if not used_quick:
            data = None
            markdown = ""
            _fb_url = "facebook.com" in ul or "fb.com" in ul or "fb.watch" in ul
            if _fb_url and not getattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", False):
                try:
                    mob = crawl_facebook_mobile(crawl_url, timeout=max(8, min(int(crawl_timeout), 55)))
                    md_fb = (mob.get("markdown") or "").strip()
                    if not mob.get("is_login_wall") and md_fb:
                        data = {"title": mob.get("title") or "", "markdown": md_fb}
                        markdown = md_fb
                except Exception:
                    data = None
                    markdown = ""
            else:
                try:
                    data = crawl4ai_url(crawl_url, timeout=max(8, int(crawl_timeout)))
                    markdown = (data.get("markdown") or "").strip()
                except Crawl4aiError:
                    data = None
                    markdown = ""

            if data and markdown:
                title = data.get("title") or _extract_title(markdown, fallback_title)
            elif _looks_like_news_url(crawl_url):
                # Fast fallback for news pages to avoid dropping all results when Crawl4AI is unstable.
                try:
                    q_title, q_content = _quick_extract_news_article(
                        crawl_url,
                        timeout=min(10, max(5, int(crawl_timeout))),
                    )
                    if q_title:
                        title = q_title
                    content_text = q_content
                except Exception:
                    continue
            else:
                continue
        _is_fb = (
            "facebook.com" in ul
            or "fb.com" in ul
            or "fb.watch" in ul
        )
        if _is_fb:
            content_text = clean_facebook_article_text(markdown)
            if not (title and len(title) > 3) or title.lower().strip("| ").endswith("facebook"):
                ft = _extract_title(markdown, fallback_title)
                if ft and len(ft) > 3:
                    title = ft
        elif not content_text:
            content_text = clean_article_text(markdown, strip_social_noise=True, preserve_paragraphs=False)
        if max_chars and max_chars > 0:
            content_text = content_text[:max_chars]
        if not content_text and markdown:
            plain_fallback = markdown_to_text(markdown).strip()
            if max_chars and max_chars > 0:
                plain_fallback = plain_fallback[:max_chars]
            content_text = plain_fallback
        if not content_text:
            continue

        keywords = extract_keywords(content_text)
        negative_sentences = extract_negative_sentences(content_text)
        base_source = source or fallback_title
        article_hash = content_hash(content_text)

        matched_topic = None
        matched_keywords_list = []

        if topic_id:
            # If user selected a specific topic, force assign it even if keywords don't perfectly match
            matched_topic = topics[0]
            _, matched_keywords_list = _match_topic_relaxed(
                text=f"{title}. {content_text}",
                main_keyword=matched_topic.main_keyword,
                related_keywords=json.loads(matched_topic.related_keywords) if matched_topic.related_keywords else [],
                exclude_keywords=json.loads(matched_topic.exclude_keywords) if matched_topic.exclude_keywords else [],
            )
        else:
            # Auto assign to the first matching topic
            for topic in topics:
                related = json.loads(topic.related_keywords) if topic.related_keywords else []
                exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
                matched, matched_keywords = _match_topic_relaxed(
                    text=f"{title}. {content_text}",
                    main_keyword=topic.main_keyword,
                    related_keywords=related,
                    exclude_keywords=exclude,
                )
                if matched:
                    matched_topic = topic
                    matched_keywords_list = matched_keywords
                    break
            
            # If no topic matched, assign to 'Dư luận chung' or the first available topic
            if not matched_topic:
                default_topic = next((t for t in topics if t.name == "Dư luận chung"), None)
                matched_topic = default_topic if default_topic else (topics[0] if topics else None)

        if not matched_topic:
            continue

        # Topic-aware dedup:
        # - Với auto-monitor theo topic: chỉ dedup trong cùng topic.
        # - Cho phép cùng URL xuất hiện ở topic khác (dùng URL fragment riêng theo topic để tránh unique conflict).
        if topic_id and matched_topic:
            exists = db.query(NewsArticle).filter(
                NewsArticle.topic_id == matched_topic.id,
                (NewsArticle.source_url == url) | (NewsArticle.content_hash == article_hash)
            ).first()
        else:
            exists = db.query(NewsArticle).filter(
                (NewsArticle.source_url == url) | (NewsArticle.content_hash == article_hash)
            ).first()

        fit = evaluate_article_topic_fit(title, content_text, matched_topic)
        meta_json = relevance_meta_json(fit) if fit.get("ok") else None
        if not fit.get("ok"):
            results.append(
                {
                    "title": title,
                    "content": content_text,
                    "source": base_source,
                    "source_url": url,
                    "sentiment": "neutral",
                    "sentiment_score": 0.5,
                    "topic_id": matched_topic.id,
                    "topic_name": matched_topic.name,
                    "matched_keywords": matched_keywords_list,
                    "topic_keywords": matched_keywords_list,
                    "keywords": keywords,
                    "highlights": [],
                    "negative_sentences": negative_sentences,
                    "published_date": None,
                    "saved": False,
                    "relevance_rejected": True,
                    "reject_reason": fit.get("reject_reason"),
                    "relevance_score": fit.get("combined_score"),
                }
            )
            continue

        if not exists:
            cap = int(getattr(settings, "TOPIC_MAX_ARTICLES_PER_SOURCE_PER_DAY", 8) or 0)
            host_key = _source_from_url(url)
            if cap > 0 and host_key and _articles_today_for_host(db, matched_topic.id, host_key) >= cap:
                results.append(
                    {
                        "title": title,
                        "content": content_text,
                        "source": base_source,
                        "source_url": url,
                        "sentiment": "neutral",
                        "sentiment_score": 0.5,
                        "topic_id": matched_topic.id,
                        "topic_name": matched_topic.name,
                        "matched_keywords": matched_keywords_list,
                        "topic_keywords": matched_keywords_list,
                        "keywords": keywords,
                        "highlights": [],
                        "negative_sentences": negative_sentences,
                        "published_date": None,
                        "saved": False,
                        "source_quota_exceeded": True,
                        "relevance_score": fit.get("combined_score"),
                    }
                )
                continue

        sentiment_data = analyze_sentiment(content_text or title)
        emotion_data   = ml_service.detect_emotion((content_text or title)[:512])
        highlights = _highlight_sentences(content_text, sentiment_data.get("label", "neutral"))
        summary_text = summarize_article_content(title, content_text)
        if not summary_text:
            summary_text = (content_text or title or "")[:280]
        saved = False
        if not exists:
            source_url_to_store = url
            if topic_id and matched_topic:
                global_same_url = db.query(NewsArticle).filter(NewsArticle.source_url == url).first()
                if global_same_url and global_same_url.topic_id != matched_topic.id:
                    source_url_to_store = f"{url}#reputa-topic-{matched_topic.id}"
                    if len(source_url_to_store) > 500:
                        source_url_to_store = source_url_to_store[:460] + f"#rt-{matched_topic.id}-{uuid4().hex[:8]}"
                    # Ensure unique in the rare case suffix already exists
                    if db.query(NewsArticle).filter(NewsArticle.source_url == source_url_to_store).first():
                        source_url_to_store = f"{source_url_to_store}-{uuid4().hex[:6]}"
                        source_url_to_store = source_url_to_store[:500]
            article = NewsArticle(
                topic_id=matched_topic.id,
                title=title,
                content=content_text,
                summary=summary_text[:600],
                source=base_source,
                source_url=source_url_to_store,
                sentiment=sentiment_data.get("label", "neutral"),
                sentiment_score=sentiment_data.get("score", 0.5),
                emotion_label=emotion_data.get("label", "neutral"),
                published_date=None,
                content_hash=article_hash,
                relevance_score=fit.get("combined_score"),
                relevance_meta=meta_json,
            )
            try:
                with db.begin_nested():
                    db.add(article)
                    db.flush()
                saved = True
            except IntegrityError:
                # Race insert hoặc URL trùng ngoài dự kiến -> lấy lại row hiện có
                exists_after = db.query(NewsArticle).filter(NewsArticle.source_url == source_url_to_store).first()
                if exists_after:
                    article = exists_after
                else:
                    continue
        else:
            article = exists
            existing_content_len = len(article.content or "")
            should_upgrade_existing = (
                not article.content_hash
                or (article.source or "").startswith("auto-monitor")
                or len(content_text or "") > max(existing_content_len + 120, 600)
            )
            if should_upgrade_existing:
                article.title = title
                article.content = content_text
                article.summary = summary_text[:600]
                if (article.source or "").startswith("auto-monitor"):
                    article.source = base_source
                article.sentiment = sentiment_data.get("label", "neutral")
                article.sentiment_score = sentiment_data.get("score", 0.5)
                article.emotion_label = emotion_data.get("label", "neutral")
                article.content_hash = article_hash
                article.relevance_score = fit.get("combined_score")
                article.relevance_meta = meta_json
                saved = True

        results.append({
            "title": title,
            "content": content_text,
            "source": base_source,
            "source_url": url,
            "sentiment": sentiment_data.get("label", "neutral"),
            "sentiment_score": sentiment_data.get("score", 0.5),
            "topic_id": matched_topic.id,
            "topic_name": matched_topic.name,
            "matched_keywords": matched_keywords_list,
            "topic_keywords": matched_keywords_list,
            "keywords": keywords,
            "highlights": highlights,
            "negative_sentences": negative_sentences,
            "published_date": None,
            "saved": saved,
            "relevance_score": fit.get("combined_score"),
        })

        if crawl_comments and article:
            comments_data = []
            url_lower = url.lower()
            if _auto_monitor_tuoitre_host(url):
                comments_data = crawl_tuoitre_comments(url, limit=comment_limit)
            elif "vnexpress.net" in url_lower:
                comments_data = crawl_vnexpress_comments(url, limit=comment_limit)
            elif "dantri.com.vn" in url_lower:
                comments_data = crawl_dantri_comments(url, limit=comment_limit)
            elif "thanhnien.vn" in url_lower:
                comments_data = crawl_thanhnien_comments(url, limit=comment_limit)
            elif "youtube.com" in url_lower or "youtu.be" in url_lower:
                try:
                    from backend.services.youtube_service import extract_video_id, get_video_comments, is_youtube_configured
                    if is_youtube_configured():
                        vid = extract_video_id(url)
                        if vid:
                            comments_data = get_video_comments(vid, max_results=comment_limit)
                except Exception:
                    pass
            elif "facebook.com" in url_lower or "fb.com" in url_lower:
                comments_data = crawl_facebook_comments(markdown, crawl_url, limit=comment_limit)
            elif detect_social_platform(url) in {"tiktok", "instagram"}:
                comments_data = extract_social_comments_from_markdown(
                    markdown,
                    source=detect_social_platform(url),
                    limit=comment_limit,
                )
                for c in comments_data:
                    c["article_url"] = url

            for comment in comments_data:
                comment_hash = build_comment_hash(
                    article_url=comment["article_url"],
                    comment_text=comment["comment_text"],
                    created_at=comment["created_at"],
                )
                exists_comment = db.query(Comment).filter(
                    Comment.comment_hash == comment_hash,
                    Comment.news_article_id == article.id,
                ).first()
                if exists_comment:
                    continue
                row = Comment(
                    news_article_id=article.id,
                    source=comment["source"],
                    article_url=comment["article_url"],
                    comment_text=comment["comment_text"],
                    username=comment.get("username"),
                    like_count=comment["like_count"],
                    reply_count=comment["reply_count"],
                    created_at=comment["created_at"],
                    sentiment=comment["sentiment"],
                    sentiment_score=comment["sentiment_score"],
                    emotion_label=ml_service.detect_emotion(
                        comment["comment_text"][:256]
                    ).get("label", "neutral"),
                    comment_hash=comment_hash,
                )
                db.add(row)
                collected_comments.append(row)

    db.commit()
    
    if task_id:
        send_ws_sync(current_user.id, {
            "type": "CRAWL_COMPLETE",
            "task_id": task_id,
            "progress": 100
        })

    return results, collected_comments
