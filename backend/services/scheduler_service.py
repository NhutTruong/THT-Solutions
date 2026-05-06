import logging
import urllib.parse
import json
import time
import threading
from datetime import datetime, timedelta
from urllib.parse import urlparse
from uuid import uuid4

import feedparser
import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, update, or_

from apscheduler.schedulers.background import BackgroundScheduler
from backend.database import SessionLocal
from backend.models import User, Topic, NewsArticle, CrawlRun
from backend.services.crawl_service import run_crawl
from backend.config import settings
from backend.utils.ai_service import analyze_sentiment
from backend.api.crawl import (
    DEFAULT_MONITORING_NEWS_SOURCES,
    is_auto_monitor_news_host,
    _compose_effective_monitoring_query,
    _collect_platform_candidates,
    _select_top_trending_urls,
    _normalize_interest_keywords,
    _is_url_allowed_for_news_hosts,
    _news_hosts_from_topic_description,
    _news_scope_from_topic_description,
    _topic_query_text_from_description,
    _cleanup_old_topic_articles,
    _topic_article_keep_limit,
    _select_rss_news_top_urls,
    _stable_news_target_count,
    _is_vnexpress_only_mode,
)
from backend.services.db_write_lock import (
    acquire_background_write_lock,
    release_background_write_lock,
)
from backend.services.llm_service import get_llm_runtime_metrics

logger = logging.getLogger("reputa_autopilot")

_THROTTLE_LOCK = threading.Lock()
_THROTTLED_LAST: dict[str, float] = {}
_AUTO_METRICS_LOCK = threading.Lock()
_AUTO_METRICS = {
    "cycles_total": 0,
    "autopilot_skipped_lock_total": 0,
    "new_articles_total": 0,
}
_AUTO_LAST_SUMMARY_TS = 0.0
_AUTO_SUMMARY_INTERVAL_S = 600.0
_AUTO_STATUS_LOCK = threading.Lock()
_AUTO_LAST_CYCLE_STATUS: dict[str, object] = {
    "running": False,
    "last_started_at": None,
    "last_finished_at": None,
    "last_elapsed_seconds": 0.0,
    "users_checked": 0,
    "topics_checked": 0,
    "topics_crawled": 0,
    "articles_added_total": 0,
    "topics_zero_result": 0,
    "skipped_lock": False,
    "last_error": "",
    "zero_reasons": {},
}


def _log_throttled(level: int, key: str, every_seconds: float, message: str, *args) -> bool:
    now = time.monotonic()
    with _THROTTLE_LOCK:
        last = _THROTTLED_LAST.get(key, 0.0)
        if now - last < every_seconds:
            return False
        _THROTTLED_LAST[key] = now
    logger.log(level, message, *args)
    return True


def _auto_metric_inc(key: str, amount: int = 1) -> None:
    global _AUTO_LAST_SUMMARY_TS
    now = time.monotonic()
    with _AUTO_METRICS_LOCK:
        _AUTO_METRICS[key] = int(_AUTO_METRICS.get(key, 0)) + amount
        if now - _AUTO_LAST_SUMMARY_TS < _AUTO_SUMMARY_INTERVAL_S:
            return
        _AUTO_LAST_SUMMARY_TS = now
        snapshot = dict(_AUTO_METRICS)
    logger.info(
        "[AUTO-PILOT] 10m summary cycles=%s skipped_lock=%s new_articles=%s llm_quota_429_total=%s llm_fallback_total=%s",
        snapshot.get("cycles_total", 0),
        snapshot.get("autopilot_skipped_lock_total", 0),
        snapshot.get("new_articles_total", 0),
        get_llm_runtime_metrics().get("llm_quota_429_total", 0),
        get_llm_runtime_metrics().get("llm_fallback_total", 0),
    )


def _set_auto_cycle_status(**kwargs) -> None:
    with _AUTO_STATUS_LOCK:
        _AUTO_LAST_CYCLE_STATUS.update(kwargs)


def get_auto_pilot_cycle_status() -> dict[str, object]:
    with _AUTO_STATUS_LOCK:
        return dict(_AUTO_LAST_CYCLE_STATUS)

scheduler: BackgroundScheduler | None = None
AUTO_PILOT_MAX_RUN_SECONDS = max(15, int(getattr(settings, "AUTO_PILOT_MAX_RUN_SECONDS", 25) or 25))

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

WEAK_INTENT_WORDS = {
    "mua", "ban", "bán", "muon", "muốn", "can", "cần", "tim", "tìm", "xem",
    "hoi", "hỏi", "tu", "tư", "van", "vấn", "review", "so", "sơ", "sanh", "sánh",
    "gia", "giá", "tot", "tốt", "nhat", "nhất",
}


def _safe_shutdown_scheduler_instance(s: BackgroundScheduler | None) -> None:
    if s is None:
        return
    try:
        s.pause()
    except Exception:
        pass
    try:
        s.remove_all_jobs()
    except Exception:
        pass
    try:
        s.shutdown(wait=False)
    except Exception:
        pass


def _host_from_url(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").replace("www.", "").lower()
    except Exception:
        return ""


def _decode_bing_apiclick_url(url: str) -> str:
    try:
        parsed = urlparse(url or "")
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


def _is_url_allowed_for_platforms(url: str, platforms: list[str]) -> bool:
    host = _host_from_url(url)
    base_host = host.replace("www.", "").lower()
    pset = {p.lower().strip() for p in (platforms or []) if p}
    if not pset:
        return True
    if "facebook" in pset and ("facebook.com" in host or "fb.com" in host):
        return True
    if "youtube" in pset and ("youtube.com" in host or "youtu.be" in host):
        return True
    if "tiktok" in pset and ("tiktok.com" in host):
        return True
    if "news" in pset:
        return is_auto_monitor_news_host(base_host)
    return False


def _topic_already_stored_same_article(db, topic_id: int, base_url: str) -> bool:
    """True if this topic already has a row for the canonical URL (plain or #reputa-topic- fragment)."""
    u = (base_url or "").strip()
    if not u:
        return True
    suff = f"#reputa-topic-{topic_id}"
    row = (
        db.query(NewsArticle.id)
        .filter(
            NewsArticle.topic_id == topic_id,
            or_(NewsArticle.source_url == u, NewsArticle.source_url == f"{u}{suff}"),
        )
        .first()
    )
    return row is not None


def _topic_seed_text(topic: Topic, intent_keywords: list[str]) -> str:
    prefix = "Giám sát tự động cho chủ đề:"
    desc = (topic.description or "").strip()
    if desc.lower().startswith(prefix.lower()):
        raw = desc[len(prefix):].strip()
        if raw:
            return raw
    if intent_keywords:
        return intent_keywords[0]
    return topic.main_keyword


def _parse_feed_with_timeout(url: str, timeout_seconds: int = 8):
    try:
        response = requests.get(
            url,
            timeout=timeout_seconds,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        return feedparser.parse(response.content)
    except Exception as e:
        logger.warning(f"[AUTO-PILOT] Feed timeout/error: {e} | {url}")
        return feedparser.FeedParserDict(entries=[])


def _recency_score(published_parsed) -> float:
    if not published_parsed:
        return 0.4
    try:
        published_dt = datetime(*published_parsed[:6])
    except Exception:
        return 0.4
    delta_hours = max(0.0, (datetime.utcnow() - published_dt).total_seconds() / 3600.0)
    if delta_hours <= 6:
        return 1.0
    if delta_hours <= 24:
        return 0.8
    if delta_hours <= 72:
        return 0.55
    return 0.3


def _keyword_match_score(title: str, query: str) -> float:
    title_l = (title or "").lower()
    tokens = [t for t in (query or "").lower().split() if len(t) >= 3]
    if not tokens:
        return 0.5
    hits = sum(1 for t in tokens if t in title_l)
    return min(1.0, 0.3 + (hits / max(1, len(tokens))) * 0.7)


def fetch_rss_candidates(keyword: str, max_links: int = 5) -> list[dict]:
    """Lấy danh sách candidate kèm điểm ưu tiên từ Google News RSS theo từ khóa"""
    encoded_kw = urllib.parse.quote(keyword)
    rss_url = f"https://news.google.com/rss/search?q={encoded_kw}&hl=vi&gl=VN&ceid=VN:vi"
    try:
        feed = _parse_feed_with_timeout(rss_url, timeout_seconds=8)
        candidates: list[dict] = []
        for entry in feed.entries[:max_links]:
            link = (entry.get("link") or "").strip()
            if not link:
                continue
            link = _decode_bing_apiclick_url(link)
            host = _host_from_url(link)
            authority = SOURCE_AUTHORITY_SCORE.get(host, 0.7)
            recency = _recency_score(entry.get("published_parsed"))
            match = _keyword_match_score(entry.get("title", ""), keyword)
            score = round((authority * 0.35) + (recency * 0.4) + (match * 0.25), 4)
            candidates.append(
                {
                    "url": link,
                    "score": score,
                    "title": (entry.get("title") or "").strip(),
                }
            )
        return candidates
    except Exception as e:
        logger.error(f"Error fetching RSS for {keyword}: {e}")
        return []


def fetch_bing_news_candidates(keyword: str, max_links: int = 5) -> list[dict]:
    encoded_kw = urllib.parse.quote(keyword)
    rss_url = f"https://www.bing.com/news/search?q={encoded_kw}&format=rss&mkt=vi-vn"
    try:
        feed = _parse_feed_with_timeout(rss_url, timeout_seconds=8)
        candidates: list[dict] = []
        for entry in feed.entries[:max_links]:
            link = _decode_bing_apiclick_url((entry.get("link") or "").strip())
            if not link:
                continue
            host = _host_from_url(link)
            authority = SOURCE_AUTHORITY_SCORE.get(host, 0.72)
            recency = _recency_score(entry.get("published_parsed"))
            match = _keyword_match_score(entry.get("title", ""), keyword)
            score = round((authority * 0.4) + (recency * 0.35) + (match * 0.25), 4)
            candidates.append(
                {
                    "url": link,
                    "score": score,
                    "title": (entry.get("title") or "").strip(),
                }
            )
        return candidates
    except Exception as e:
        logger.error(f"Error fetching Bing News RSS for {keyword}: {e}")
        return []


def _build_queries(main_keyword: str, intent_keywords: list[str], platforms: list[str]) -> list[str]:
    base_keywords = [main_keyword] + [kw for kw in intent_keywords if kw != main_keyword]
    filtered_keywords: list[str] = []
    for kw in base_keywords:
        key = (kw or "").lower().strip()
        if not key:
            continue
        if " " not in key and key in WEAK_INTENT_WORDS:
            continue
        filtered_keywords.append(kw)
    base_keywords = filtered_keywords
    base_keywords = [kw for kw in base_keywords if kw][:4]
    if not base_keywords:
        return []
    queries: list[str] = []
    for kw in base_keywords:
        if "news" in platforms:
            queries.append(kw)
        if "facebook" in platforms:
            queries.append(f"{kw} facebook")
        if "youtube" in platforms:
            queries.append(f"{kw} youtube")
        if "tiktok" in platforms:
            queries.append(f"{kw} tiktok")
    seen = set()
    out = []
    for q in queries:
        key = q.lower().strip()
        if key not in seen:
            seen.add(key)
            out.append(q)
    return out[:8]

UNRELIABLE_ONLY_PLATFORMS = {"facebook", "tiktok"}


def _auto_upgrade_platforms(db, topic, monitor_platforms: list[str]) -> list[str]:
    """
    If a topic only has unreliable platforms (facebook/tiktok), auto-add 'news'
    so the auto-pilot can actually find content.
    """
    reliable = [p for p in monitor_platforms if p not in UNRELIABLE_ONLY_PLATFORMS]
    if reliable:
        return monitor_platforms

    upgraded = ["news"] + monitor_platforms
    topic.monitor_platforms = json.dumps(upgraded, ensure_ascii=False)
    db.flush()
    logger.info(
        f"[AUTO-PILOT] Auto-upgraded topic '{topic.name}' platforms: {monitor_platforms} -> {upgraded}"
    )
    return upgraded


def run_auto_pilot():
    """Job chạy ngầm: Tự động Crawl các Topic đang kích hoạt"""
    started_wall = datetime.utcnow()
    cycle_started = time.monotonic()
    users_checked = 0
    topics_checked = 0
    topics_crawled = 0
    articles_added_total = 0
    topics_zero_result = 0
    zero_reasons: dict[str, int] = {}
    _set_auto_cycle_status(
        running=True,
        skipped_lock=False,
        last_started_at=started_wall.isoformat() + "Z",
        last_finished_at=None,
        last_error="",
        users_checked=0,
        topics_checked=0,
        topics_crawled=0,
        articles_added_total=0,
        topics_zero_result=0,
        zero_reasons={},
    )
    _auto_metric_inc("cycles_total", 1)
    if not acquire_background_write_lock(blocking=False):
        _auto_metric_inc("autopilot_skipped_lock_total", 1)
        _set_auto_cycle_status(
            running=False,
            skipped_lock=True,
            last_finished_at=datetime.utcnow().isoformat() + "Z",
            last_elapsed_seconds=round(time.monotonic() - cycle_started, 2),
            last_error="background_writer_busy",
        )
        _log_throttled(
            logging.DEBUG,
            "autopilot_writer_busy",
            300.0,
            "[AUTO-PILOT] Bỏ qua chu kỳ: background writer đang bận.",
        )
        return
    logger.info(f"[{datetime.now()}] [AUTO-PILOT] Bắt đầu rà soát dư luận...")
    started_at = time.monotonic()
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.is_active == True).all()
        for user in users:
            users_checked += 1
            if time.monotonic() - started_at > AUTO_PILOT_MAX_RUN_SECONDS:
                logger.warning(
                    "[AUTO-PILOT] Hết time budget (%.0fs), dừng vòng user=%s — sẽ tiếp tục tick sau.",
                    AUTO_PILOT_MAX_RUN_SECONDS,
                    user.id,
                )
                break
            all_topics = db.query(Topic).filter(
                Topic.user_id == user.id,
                Topic.is_active == True,
            ).all()
            topics = [t for t in all_topics if t.auto_monitor_enabled]
            paused = [t for t in all_topics if not t.auto_monitor_enabled]
            logger.debug(
                f"[AUTO-PILOT] User {user.id}: "
                f"{len(topics)} active: {[t.name for t in topics]}, "
                f"{len(paused)} paused: {[t.name for t in paused]}"
            )
            if not topics:
                continue
            
            for topic in topics:
                if time.monotonic() - started_at > AUTO_PILOT_MAX_RUN_SECONDS:
                    logger.warning("[AUTO-PILOT] Hết time budget trong khi quét topic, sẽ tiếp tục ở vòng kế tiếp.")
                    break

                try:
                    # Re-fetch topic from DB to get the LATEST auto_monitor_enabled state
                    db.expire(topic)
                    topic = db.get(Topic, topic.id)
                    if not topic or not topic.auto_monitor_enabled:
                        logger.debug(f"[AUTO-PILOT] Skip topic '{getattr(topic, 'name', '?')}' — auto_monitor_enabled=False")
                        continue

                    interval = max(1, min(30, int(topic.auto_monitor_interval_minutes or 15)))
                    now = datetime.utcnow()
                    if topic.last_auto_crawled_at and now - topic.last_auto_crawled_at < timedelta(minutes=interval):
                        continue
                    topics_checked += 1

                    intent_keywords = json.loads(topic.intent_keywords) if topic.intent_keywords else []
                    monitor_platforms = json.loads(topic.monitor_platforms) if topic.monitor_platforms else ["news"]
                    monitor_platforms = _auto_upgrade_platforms(db, topic, monitor_platforms)
                    # Chuẩn hóa lại keyword để tránh các token yếu gây nhiễu
                    raw_seed = _topic_query_text_from_description(topic.description or "", _topic_seed_text(topic, intent_keywords) or topic.main_keyword)
                    topic_seed = _compose_effective_monitoring_query(topic.name, raw_seed)
                    keywords = _normalize_interest_keywords(topic_seed) or [topic.main_keyword]
                    preferred_news_hosts = _news_hosts_from_topic_description(topic.description or "")
                    preferred_news_scope = _news_scope_from_topic_description(topic.description or "")
                    if "news" in monitor_platforms and not preferred_news_hosts:
                        preferred_news_hosts = list(DEFAULT_MONITORING_NEWS_SOURCES)
                    logger.debug(
                        f"[AUTO-PILOT] Quét chủ đề: {topic.name} | Platforms: {monitor_platforms} | Keywords: {keywords[:4]}"
                    )

                    plat_set = {(p or "").strip().lower() for p in (monitor_platforms or [])}
                    stable_news_mode = "news" in plat_set and len(plat_set) == 1

                    # Chỉ báo điện tử (news): dùng cùng pipeline RSS/query như Monitoring setup — trending-only hay trùng URL cũ, không vào được bài mới.
                    if stable_news_mode:
                        vnexpress_only_mode = _is_vnexpress_only_mode(monitor_platforms, preferred_news_hosts)
                        stable_top_n = _stable_news_target_count(30, vnexpress_only_mode)
                        candidates, selected_urls = _select_rss_news_top_urls(
                            topic_query=topic_seed,
                            news_hosts=preferred_news_hosts or None,
                            news_scope=preferred_news_scope or "auto",
                            top_n=max(24, stable_top_n),
                        )
                        logger.debug(
                            "[AUTO-PILOT] News-only: RSS/stable pipeline | urls=%s candidates=%s",
                            len(selected_urls),
                            len(candidates),
                        )
                    else:
                        candidates = _collect_platform_candidates(
                            keywords=keywords,
                            platforms=monitor_platforms,
                            limit_per_query=4,
                            topic_query=topic_seed,
                            news_hosts=preferred_news_hosts,
                            news_scope=preferred_news_scope,
                        )
                        selected_urls = _select_top_trending_urls(candidates, max_urls=30)
                        if "news" in monitor_platforms:
                            selected_urls = [
                                u for u in selected_urls if _is_url_allowed_for_news_hosts(u, preferred_news_hosts)
                            ]
                    if not selected_urls:
                        zero_reasons["no_candidates"] = int(zero_reasons.get("no_candidates", 0)) + 1
                        logger.debug(
                            "[AUTO-PILOT] selected_urls rỗng | topic=%r | platforms=%s | news_hosts=%s | candidates=%d",
                            topic.name,
                            monitor_platforms,
                            preferred_news_hosts,
                            len(candidates),
                        )
                    crawl_run = CrawlRun(
                        user_id=user.id,
                        topic_id=topic.id,
                        trigger_type="autopilot",
                        status="running",
                        total_candidates=len(candidates),
                        selected_urls_count=len(selected_urls),
                        selected_urls_json=json.dumps(selected_urls, ensure_ascii=False),
                    )
                    db.add(crawl_run)
                    db.flush()
                    crawl_run_id = crawl_run.id
                    topic_id_saved = topic.id

                    new_cap = 14 if stable_news_mode else 8
                    # Loại bỏ các URL đã crawl
                    new_urls = []
                    seen_urls = set()
                    for u in selected_urls:
                        if not u or u in seen_urls:
                            continue
                        if not _is_url_allowed_for_platforms(u, monitor_platforms):
                            continue
                        seen_urls.add(u)
                        if _topic_already_stored_same_article(db, topic_id_saved, u):
                            continue
                        new_urls.append(u)
                        if len(new_urls) >= new_cap:
                            break
                        
                    if new_urls:
                        logger.info(f"[AUTO-PILOT] Tìm thấy {len(new_urls)} bài viết mới cho '{topic.main_keyword}'")
                        _auto_metric_inc("new_articles_total", len(new_urls))
                        topics_crawled += 1
                        results, comments = run_crawl(
                            urls=new_urls,
                            db=db,
                            current_user=user,
                            topic_id=topic_id_saved,
                            source="Auto-Pilot/News",
                            crawl_comments=True,
                            comment_limit=48,
                            crawl_timeout=11,
                        )
                        # Sau commit trong run_crawl: expire identity map rồi đọc lại PK (SA 2.x).
                        db.expire_all()
                        crawl_run = db.get(CrawlRun, crawl_run_id)
                        if crawl_run is None:
                            crawl_run = db.scalar(select(CrawlRun).where(CrawlRun.id == crawl_run_id))
                        topic = db.get(Topic, topic_id_saved)
                        if topic is None:
                            topic = db.scalar(select(Topic).where(Topic.id == topic_id_saved))
                        if not crawl_run:
                            logger.error(
                                "[AUTO-PILOT] CrawlRun id=%s không đọc lại được sau commit — "
                                "đánh dấu terminal để không orphan running.",
                                crawl_run_id,
                            )
                            try:
                                db.execute(
                                    update(CrawlRun)
                                    .where(CrawlRun.id == crawl_run_id)
                                    .values(
                                        status="partial",
                                        finished_at=datetime.utcnow(),
                                        crawled_failed_count=len(new_urls),
                                        crawled_success_count=len(results),
                                        comments_count=len(comments),
                                    )
                                )
                                db.commit()
                            except Exception as exc:
                                logger.warning("[AUTO-PILOT] Không update CrawlRun orphan: %s", exc)
                                db.rollback()
                            continue

                        if not results:
                            saved = 0
                            for c in candidates[:8]:
                                u = (c.get("url") or "").strip()
                                if not u:
                                    continue
                                if not _is_url_allowed_for_platforms(u, monitor_platforms):
                                    continue
                                exists = db.query(NewsArticle).filter(
                                    NewsArticle.topic_id == topic_id_saved,
                                    NewsArticle.source_url == u,
                                ).first()
                                if exists:
                                    continue
                                source_url_to_store = u
                                global_same_url = db.query(NewsArticle).filter(NewsArticle.source_url == u).first()
                                if global_same_url and global_same_url.topic_id != topic_id_saved:
                                    source_url_to_store = f"{u}#reputa-topic-{topic_id_saved}"
                                    if len(source_url_to_store) > 500:
                                        source_url_to_store = source_url_to_store[:460] + f"#rt-{topic_id_saved}-{uuid4().hex[:8]}"
                                fb_title = (c.get("title") or "").strip() or f"Tin liên quan: {topic.main_keyword}"
                                sentiment_data = analyze_sentiment(fb_title)
                                row = NewsArticle(
                                    topic_id=topic_id_saved,
                                    title=fb_title[:500],
                                    content=(f"{fb_title}. Thu thập tự động theo chu kỳ {interval} phút. Nguồn: {u}")[:500],
                                    summary=fb_title[:280],
                                    source="Auto-Pilot/Fallback",
                                    source_url=source_url_to_store[:500],
                                    sentiment=sentiment_data.get("label", "neutral"),
                                    sentiment_score=sentiment_data.get("score", 0.5),
                                )
                                if db.query(NewsArticle).filter(NewsArticle.source_url == row.source_url).first():
                                    continue
                                try:
                                    with db.begin_nested():
                                        db.add(row)
                                        db.flush()
                                    saved += 1
                                except IntegrityError:
                                    continue
                            if saved:
                                db.commit()
                                logger.info(f"[AUTO-PILOT] Fallback đã lưu {saved} bài metadata cho '{topic.main_keyword}'.")
                                crawl_run = db.get(CrawlRun, crawl_run_id) or db.scalar(
                                    select(CrawlRun).where(CrawlRun.id == crawl_run_id)
                                )
                            if crawl_run:
                                crawl_run.fallback_saved_count = saved
                        if crawl_run:
                            crawl_run.crawled_success_count = len(results)
                            crawl_run.crawled_failed_count = max(0, len(new_urls) - len(results))
                            crawl_run.comments_count = len(comments)
                            crawl_run.status = "partial" if crawl_run.crawled_failed_count > 0 else "success"
                        articles_added_total += len(results or [])
                        logger.info(f"[AUTO-PILOT] Đã xử lý xong {len(results)} bài viết mới, {len(comments)} bình luận.")
                        _cleanup_old_topic_articles(db, topic_id_saved, keep_limit=_topic_article_keep_limit(50))
                    else:
                        topics_zero_result += 1
                        if selected_urls:
                            zero_reasons["dedup_or_filtered_all"] = int(zero_reasons.get("dedup_or_filtered_all", 0)) + 1
                        logger.debug(f"[AUTO-PILOT] Chưa có tin mới cho '{topic.main_keyword}'")
                        crawl_run.crawled_success_count = 0
                        crawl_run.crawled_failed_count = 0
                        crawl_run.comments_count = 0
                        crawl_run.status = "success"
                    if crawl_run:
                        crawl_run.finished_at = datetime.utcnow()
                    if topic:
                        topic.last_auto_crawled_at = now
                    db.commit()
                except Exception as topic_exc:
                    zero_reasons["topic_exception"] = int(zero_reasons.get("topic_exception", 0)) + 1
                    logger.exception(
                        '[AUTO-PILOT] Lỗi xử lý topic topic_id=%s: %s',
                        getattr(topic, 'id', None),
                        topic_exc,
                    )
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    try:
                        db.expire_all()
                    except Exception:
                        pass
                    continue

                    
    except Exception as e:
        _set_auto_cycle_status(last_error=str(e)[:500])
        logger.error(f"[AUTO-PILOT] Lỗi định kỳ: {e}")
    finally:
        db.close()
        release_background_write_lock()
    elapsed = round(time.monotonic() - cycle_started, 2)
    _set_auto_cycle_status(
        running=False,
        skipped_lock=False,
        last_finished_at=datetime.utcnow().isoformat() + "Z",
        last_elapsed_seconds=elapsed,
        users_checked=users_checked,
        topics_checked=topics_checked,
        topics_crawled=topics_crawled,
        articles_added_total=articles_added_total,
        topics_zero_result=topics_zero_result,
        zero_reasons=dict(zero_reasons),
    )
    logger.info(
        "[AUTO-PILOT] cycle summary users_checked=%s topics_checked=%s topics_crawled=%s articles_added_total=%s topics_zero_result=%s zero_reasons=%s",
        users_checked,
        topics_checked,
        topics_crawled,
        articles_added_total,
        topics_zero_result,
        zero_reasons,
    )
    logger.info(f"[{datetime.now()}] [AUTO-PILOT] Kết thúc rà soát.")

def start_scheduler():
    global scheduler
    logger.info("Khởi động hệ thống Auto-Pilot Scheduler...")
    if scheduler is not None:
        try:
            if getattr(scheduler, "running", False):
                logger.info("[AUTO-PILOT] Scheduler đã chạy, bỏ qua khởi động lặp.")
                return
        except Exception:
            pass
        _safe_shutdown_scheduler_instance(scheduler)
    scheduler = BackgroundScheduler(daemon=True)
    tick = max(1, int(settings.AUTO_PILOT_TICK_MINUTES or 5))
    first_run = datetime.now() + timedelta(minutes=tick)
    logger.info(f"[AUTO-PILOT] Lần chạy đầu tiên lúc: {first_run} (chờ {tick} phút sau khởi động)")
    scheduler.add_job(
        run_auto_pilot,
        'interval',
        minutes=tick,
        next_run_time=first_run,
        id="auto_pilot_job",
        replace_existing=True,
        # Cho phép 1 lần gọi dự phòng chạy vào và tự thoát nhanh khi lock đang bận,
        # tránh cảnh báo APScheduler "maximum number of running instances reached".
        max_instances=2,
        coalesce=True,
        misfire_grace_time=max(300, int(tick * 60 * 1.5)),
    )
    scheduler.start()

def shutdown_scheduler():
    global scheduler
    if scheduler is not None:
        _safe_shutdown_scheduler_instance(scheduler)
        scheduler = None


def auto_pilot_scheduler_running() -> bool:
    """True khi APScheduler auto-pilot đã start và đang running."""
    return bool(scheduler is not None and getattr(scheduler, "running", False))


def auto_pilot_scheduler_jobs() -> list[dict[str, str]]:
    if scheduler is None:
        return []
    out: list[dict[str, str]] = []
    for job in scheduler.get_jobs():
        out.append(
            {
                "id": str(job.id),
                "trigger": str(job.trigger),
                "next_run_time": str(job.next_run_time),
            }
        )
    return out
