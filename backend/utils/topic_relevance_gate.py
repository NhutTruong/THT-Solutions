"""
Cổ hai pha: sau khi có title+body, quyết định có lưu bài vào chủ đề hay không.

Lớp: exclude pattern (vd. giáo dục vs chủ đề vàng) → match_topic chặt → điểm keyword
→ (tuỳ chọn) embedding cosine vs anchor chủ đề.
"""

from __future__ import annotations

import json
from typing import Any

from backend.config import settings


def _topic_seed_strings(topic) -> tuple[str, list[str]]:
    """topic_seed giống autopilot (name + mô tả quan tâm)."""
    from backend.api.crawl import (
        _compose_effective_monitoring_query,
        _topic_query_text_from_description,
    )

    intent_keywords = json.loads(topic.intent_keywords) if topic.intent_keywords else []
    fallback_kw = intent_keywords[0] if intent_keywords else topic.main_keyword
    raw = _topic_query_text_from_description(topic.description or "", fallback_kw)
    seed = _compose_effective_monitoring_query(topic.name, raw)
    return seed, intent_keywords


def evaluate_article_topic_fit(title: str, body: str, topic) -> dict[str, Any]:
    """
    Returns dict:
      ok, combined_score, keyword_score, embed_score (optional),
      matched_terms, reject_reason (if not ok), debug (small dict)
    """
    out: dict[str, Any] = {
        "ok": False,
        "combined_score": 0.0,
        "keyword_score": 0.0,
        "embed_score": None,
        "matched_terms": [],
        "reject_reason": None,
        "debug": {},
    }
    if not getattr(settings, "TOPIC_RELEVANCE_GATE_ENABLED", True):
        out["ok"] = True
        out["combined_score"] = 1.0
        out["keyword_score"] = 1.0
        out["reject_reason"] = None
        return out

    topic_seed, _intent = _topic_seed_strings(topic)
    text = f"{title or ''}\n{body or ''}".strip()
    headline = f"{title or ''} {body[:900] if body else ''}"

    from backend.api.crawl import (
        _exclude_news_candidate_for_topic,
        _normalize_interest_keywords,
        _topic_relevance_score,
    )
    from backend.utils.topic_rules import match_topic

    if _exclude_news_candidate_for_topic(topic_seed, headline):
        out["reject_reason"] = "exclude_pattern"
        out["debug"] = {"topic_seed": topic_seed[:240]}
        return out

    related = json.loads(topic.related_keywords) if topic.related_keywords else []
    exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []
    strict_ok, matched_terms = match_topic(text, topic.main_keyword, related, exclude)
    if not strict_ok:
        out["reject_reason"] = "strict_keyword_rules"
        out["matched_terms"] = list(matched_terms or [])
        return out

    keywords = _normalize_interest_keywords(topic_seed) or [topic.main_keyword]
    kw = float(_topic_relevance_score(headline, topic_seed, keywords))
    out["keyword_score"] = kw

    emb = None
    if getattr(settings, "TOPIC_RELEVANCE_EMBED_ENABLED", False):
        from backend.utils.topic_embedding import embedding_similarity

        anchor = f"{topic_seed}\n{(topic.description or '')[:1200]}".strip()
        emb = embedding_similarity(anchor, f"{title}\n{(body or '')[:3200]}")
        out["embed_score"] = emb

    wk = float(getattr(settings, "TOPIC_RELEVANCE_WEIGHT_KEYWORD", 0.58) or 0.58)
    wk = max(0.05, min(0.95, wk))
    if emb is None:
        combined = kw
    else:
        combined = wk * kw + (1.0 - wk) * float(emb)
        et = float(getattr(settings, "TOPIC_RELEVANCE_EMBED_THRESHOLD", 0.38))
        if float(emb) < et and kw < 0.42:
            out["reject_reason"] = "low_embedding_and_keyword"
            out["combined_score"] = combined
            out["matched_terms"] = list(matched_terms or [])
            return out

    out["combined_score"] = float(combined)
    min_c = float(getattr(settings, "TOPIC_RELEVANCE_MIN_COMBINED", 0.34))
    if combined < min_c:
        out["reject_reason"] = "below_combined_threshold"
        out["matched_terms"] = list(matched_terms or [])
        return out

    out["ok"] = True
    out["matched_terms"] = list(matched_terms or [])
    out["debug"] = {"topic_seed": topic_seed[:240], "kw": kw, "emb": emb}
    return out


def relevance_meta_json(fit: dict[str, Any]) -> str | None:
    """Chuỗi JSON ngắn cho cột relevance_meta."""
    try:
        payload = {
            "keyword_score": round(float(fit.get("keyword_score") or 0), 4),
            "combined_score": round(float(fit.get("combined_score") or 0), 4),
            "embed_score": fit.get("embed_score"),
            "matched_terms": fit.get("matched_terms") or [],
            "reject_reason": fit.get("reject_reason"),
        }
        return json.dumps(payload, ensure_ascii=False)[:8000]
    except Exception:
        return None
