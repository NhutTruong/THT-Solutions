from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.auth import get_current_active_user
from backend.database import get_db
from backend.models import Alert, Comment, MonitoredPage, MonitoredPost, NewsArticle, PageComment, Topic, User
from backend.rag_roadmap_flags import RAG_ROADMAP_FLAGS
from backend.services.rag_retrieval import (
    best_snippet,
    dedupe_by_url,
    diversify_evidences,
    filter_score_margin,
    fold,
    interest_rate_query_intent,
    passes_lexical_intent_gates,
    query_terms,
    score_text_lexical,
)
from backend.services.llm_service import generate_rag_answer_grounded

router = APIRouter(prefix="/rag-chat", tags=["RAG Chat"])


class RagChatTurn(BaseModel):
    role: str = Field(..., description="user | assistant")
    content: str = Field(..., max_length=2000)


class RagChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    topic_id: Optional[int] = None
    days: int = 14
    limit: int = 8
    allow_general_knowledge: bool = False
    platform_scope: str = Field("both", description="news | social | both")
    detail_level: str = Field("normal", description="compact | normal | detailed")
    include_debug: bool = False
    history: list[RagChatTurn] = Field(default_factory=list, max_length=10)
    source_filter: Optional[str] = None
    severity_filter: Optional[str] = None
    alert_id: Optional[int] = None


class RagEvidence(BaseModel):
    ref_id: int = 1
    type: str
    title: str
    source: Optional[str] = None
    source_url: Optional[str] = None
    snippet: str
    score: float
    created_at: Optional[datetime] = None


class SuggestedClarification(BaseModel):
    label: str
    question: str


class SuggestedAction(BaseModel):
    id: str
    label: str
    path: str
    description: str = ""


class RagChatResponse(BaseModel):
    answer: str
    confidence: str
    key_points: list[str] = []
    recommended_next_steps: list[str] = []
    needs_more_data: bool = False
    evidences: list[RagEvidence]
    suggested_questions: list[str] = []
    grounding: str = "grounded"  # grounded | partial | no_data
    answer_mode: str = "internal"  # internal | general
    rewritten_query: Optional[str] = None
    needs_clarification: bool = False
    suggested_clarifications: list[SuggestedClarification] = []
    suggested_actions: list[SuggestedAction] = []
    llm_used: bool = False
    llm_error: Optional[str] = None
    retrieval_debug: Optional[dict[str, Any]] = None
    retrieval_summary: dict[str, Any] = Field(default_factory=dict)
    answer_blocks: dict[str, Any] = Field(default_factory=dict)


_fold = fold


def _tokens(text: str) -> list[str]:
    return query_terms(text)


def _score_text(text: str, terms: list[str]) -> float:
    s, _ = score_text_lexical(text, terms)
    return s


_snippet = best_snippet


def _rewrite_query_vi(q: str) -> str:
    s = re.sub(r"\s+", " ", (q or "").strip())
    if not s:
        return s
    return s


def _is_vague(question: str) -> bool:
    t = _fold(question.strip())
    if len(t) < 6:
        return True
    vague = [
        "the nao", "nhu the nao", "ra sao", "sao roi", "tong quan", "tinh hinh the nao",
        "hom nay the nao", "the nao roi", "gi vay", "chuyen gi",
    ]
    if any(p in t for p in vague) and len(t) < 55:
        return True
    if len(t) < 18 and " " not in t:
        return True
    return False


def _extract_percent_lines(evidences: list[RagEvidence]) -> list[str]:
    lines: list[str] = []
    seen = set()
    for ev in evidences:
        for match in re.finditer(
            r"(?<!\d)(\d{1,2}(?:[,.]\d{1,2})?)\s*(?:%|%/năm|%/nam|phần trăm)",
            ev.snippet,
            flags=re.IGNORECASE,
        ):
            value = match.group(0)
            key = (value, ev.title)
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"- {value}: {ev.title} ({ev.source or 'nguồn'}).")
            if len(lines) >= 6:
                return lines
    return lines


def _looks_like_question_wants_summary(question: str) -> bool:
    folded = _fold(question)
    return any(
        phrase in folded
        for phrase in [
            "tom tat", "tong quan", "diem chinh", "noi dung chinh",
            "chu de nao", "nguon nao", "rui ro", "tieu cuc", "binh luan",
        ]
    )


def _best_direct_sentence(question: str, evidences: list[RagEvidence]) -> str:
    terms = _tokens(question)
    if not evidences:
        return ""

    candidates: list[tuple[float, str, RagEvidence]] = []
    for ev in evidences[:5]:
        parts = re.split(r"(?<=[.!?。])\s+|\n+", ev.snippet or "")
        for part in parts:
            sent = re.sub(r"\s+", " ", part).strip(" -•")
            if len(sent) < 24:
                continue
            if len(sent) > 220:
                sent = sent[:220].rstrip(" ,;") + "..."
            score = _score_text(sent, terms)
            if score > 0:
                candidates.append((score + ev.score * 0.2, sent, ev))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    first = (evidences[0].snippet or evidences[0].title or "").strip()
    return first[:220].rstrip(" ,;") + ("..." if len(first) > 220 else "")


def _evidence_to_block(ev: RagEvidence) -> dict[str, Any]:
    return {
        "type": ev.type,
        "title": ev.title,
        "source": ev.source,
        "source_url": ev.source_url,
        "snippet": ev.snippet,
        "score": ev.score,
        "created_at": ev.created_at,
    }


_diversify_evidences = diversify_evidences


def _assign_ref_ids(evidences: list[RagEvidence]) -> list[RagEvidence]:
    out: list[RagEvidence] = []
    for i, ev in enumerate(evidences, start=1):
        ev2 = ev.model_copy(update={"ref_id": i})
        out.append(ev2)
    return out


def _max_fallback_bullets(question: str, detail_level: str) -> int:
    d = (detail_level or "normal").lower()
    if _looks_like_question_wants_summary(question):
        return 4 if d == "detailed" else 3
    if d == "compact":
        return 1
    if d == "detailed":
        return 3
    return 2


def _fallback_structured_answer(
    question: str, evidences: list[RagEvidence], *, reason: str, detail_level: str = "normal"
) -> str:
    if not evidences:
        return (
            "**TL;DR:**\n"
            "Trong hệ thống THT Solutions hiện **không có dữ liệu nội bộ** phù hợp để trả lời. "
            "Gợi ý: mở rộng khoảng thời gian, thêm/chọn chủ đề, bật crawl hoặc monitor nguồn.\n\n"
            f"**Giới hạn:**\n- Truy xuất chỉ từ dữ liệu đã lưu. Lý do kỹ thuật: {reason}.\n"
        )

    tldr = _best_direct_sentence(question, evidences)
    if len(tldr) > 400:
        tldr = tldr[:380].rstrip() + "…"
    n_bul = _max_fallback_bullets(question, detail_level)
    max_snip = 100 if n_bul <= 1 else (120 if n_bul == 2 else 180)
    bullets: list[str] = []
    for i, ev in enumerate(evidences[:n_bul], start=1):
        s = (ev.snippet or "")[:max_snip].rstrip() + ("…" if len(ev.snippet or "") > max_snip else "")
        if s:
            bullets.append(f"- {s} [ref {i} · {ev.source or ev.type}]")

    lim = f"Bản tóm tắt từ retrieval, **không qua LLM** (đảm bảo bám nguồn). {reason}."
    body = f"**TL;DR:**\n{tldr}\n" if tldr else "**TL;DR:**\n*(Không rút được câu ngắn gọn từ trích — xem [1]… bên dưới.)*\n"
    if bullets:
        body += "\n**Chi tiết (rút gọn):**\n" + "\n".join(bullets) + f"\n\n**Giới hạn:**\n- {lim}\n"
    else:
        body += f"\n**Giới hạn:**\n- {lim}\n"
    return body


def _build_rule_answer(question: str, evidences: list[RagEvidence]) -> tuple[str, str]:
    if not evidences:
        return (
            "Trong hệ thống hiện **không có dữ liệu đã crawl** phù hợp. "
            "Hãy: (1) mở rộng số ngày / chọn đúng chủ đề, (2) chạy crawl mới, (3) bật giám sát nguồn.",
            "low",
        )

    folded_q = _fold(question)
    wants_rates = any(word in folded_q for word in ["lai suat", "ty le", "gia", "phan tram", "%"])
    rate_lines = _extract_percent_lines(evidences) if wants_rates else []

    bullets: list[str] = []
    if rate_lines:
        direct = rate_lines[0].lstrip("- ").strip()
        bullets.extend(rate_lines[1:3])
    else:
        direct = _best_direct_sentence(question, evidences[:4])
        if _looks_like_question_wants_summary(question):
            for ev in evidences[1:min(3, len(evidences))]:
                snippet = (ev.snippet or "").strip()
                if snippet:
                    bullets.append(
                        f"- {snippet[:120].rstrip()}… (ref {ev.ref_id})."
                    )

    if not direct:
        return (
            "Các bản ghi tìm được **không khớp đủ** câu hỏi. Hãy hỏi cụ thể hơn (từ khóa, nguồn) hoặc tăng phạm vi dữ liệu.",
            "low",
        )

    confidence = "high" if len(evidences) >= 4 and evidences[0].score >= 0.5 else "medium"
    head = f"{direct} Tham chiếu trích [1]… dưới đây."
    answer_parts = [head, *([""] if bullets else [])] + [b for b in bullets if b]
    if confidence != "high" and len(evidences) < 2:
        answer_parts.append("- *Lưu ý: ít bằng chứng — nên tìm thêm trước khi kết luận công khai.*")
    return "\n".join(p for p in answer_parts if p is not None), confidence


def _build_structured_blocks(answer: str, evidences: list[RagEvidence], confidence: str) -> dict[str, Any]:
    quick = []
    why = []
    actions = []
    for line in (answer or "").splitlines():
        t = line.strip()
        if not t:
            continue
        if t.startswith("-"):
            if any(k in t.lower() for k in ("nên", "hành động", "ưu tiên", "gợi ý", "theo dõi")) and len(actions) < 5:
                actions.append(t.lstrip("- ").strip())
            elif len(why) < 3:
                why.append(t.lstrip("- ").strip())
        elif len(quick) < 4 and not t.startswith("**"):
            quick.append(t)
    if not actions:
        actions = [
            "Ưu tiên kiểm tra 2 nguồn có tín hiệu tiêu cực cao nhất.",
            "Soạn phản hồi ngắn có dữ liệu chứng minh từ nguồn trích dẫn.",
            "Theo dõi lại sau 24h để xác nhận xu hướng tăng/giảm.",
        ]
    return {
        "quick_conclusion": quick[:4],
        "why": why[:3],
        "next_actions": actions[:5],
        "evidence": [
            {
                "ref_id": e.ref_id,
                "title": e.title,
                "source": e.source,
                "source_url": e.source_url,
                "time": e.created_at.isoformat() if e.created_at else None,
                "relevance": e.score,
            }
            for e in evidences[:6]
        ],
        "confidence": {
            "level": confidence,
            "reason": "Dựa trên số lượng bằng chứng truy xuất và độ khớp từ khóa.",
        },
    }


def _clarify_presets() -> list[SuggestedClarification]:
    return [
        SuggestedClarification(
            label="7 ngày, báo + social",
            question="Tóm tắt rủi ro truyền thông 7 ngày gần đây (báo chí và bình luận đã crawl).",
        ),
        SuggestedClarification(
            label="Chỉ bài/BL tiêu cực",
            question="Liệt kê các bài hoặc bình luận tiêu cực cần chú ý trong 14 ngày.",
        ),
        SuggestedClarification(
            label="Chỉ mạng xã hội",
            question="Bài post social hoặc bình luận trên fanpage có sentiment tiêu cực gần đây nhất.",
        ),
    ]


def _action_presets() -> list[SuggestedAction]:
    return [
        SuggestedAction(
            id="alerts", label="Mở cảnh báo", path="/alerts", description="Tạo/duyệt rule theo từ khóa"
        ),
        SuggestedAction(
            id="digest", label="Digest tóm tắt", path="/digest", description="Bản tóm tắt vận hành hằng ngày"
        ),
        SuggestedAction(
            id="news", label="Giám sát báo", path="/news-monitor", description="Theo dõi bài/comment theo chủ đề"
        ),
        SuggestedAction(
            id="monitor", label="Social monitor", path="/monitor", description="Bài trên fanpage đã kết nối"
        ),
    ]


def _build_retrieval_summary(
    *,
    terms: list[str],
    days: int,
    raw_n: int,
    dedup_n: int,
    url_drop: int,
    final_n: int,
) -> dict[str, Any]:
    return {
        "retrieval_mode": "lexical_keywords_internal",
        "scoring": "bm25_like_heuristic",
        "lexical_term_count": len(terms),
        "candidates_scored": raw_n,
        "after_url_dedup": dedup_n,
        "url_duplicate_collapsed": url_drop,
        "evidences_returned": final_n,
        "time_window_days": days,
        "roadmap_flags": dict(RAG_ROADMAP_FLAGS),
    }


def _conv_context(history: list[RagChatTurn]) -> str:
    parts: list[str] = []
    for h in history[-6:]:
        c = (h.content or "")[:500]
        if c:
            parts.append(f"{h.role}: {c}")
    return "\n".join(parts)[:2000]


def _clean_plain_text(text: str) -> str:
    value = (text or "").replace("\r", "\n")
    value = re.sub(r"\[(?:ref|nguồn|source)?\s*\d+\]", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\[[^\]]+\]\(([^)]+)\)", r"\1", value)
    value = re.sub(r"[*_`#>{}\[\]]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _extract_public_sections(answer: str, answer_blocks: dict[str, Any], evidences: list[RagEvidence]) -> tuple[str, list[str], list[str]]:
    clean_answer = _clean_plain_text(answer)
    key_points = []
    for item in (answer_blocks or {}).get("why", []):
        c = _clean_plain_text(str(item))
        if c:
            key_points.append(c)
        if len(key_points) >= 5:
            break
    if not key_points:
        for ev in evidences[:3]:
            s = _clean_plain_text(ev.snippet or ev.title)
            if s:
                key_points.append(s[:180])
    next_steps = []
    for item in (answer_blocks or {}).get("next_actions", []):
        c = _clean_plain_text(str(item))
        if c:
            next_steps.append(c)
        if len(next_steps) >= 4:
            break
    if not next_steps:
        next_steps = [
            "Thu hẹp câu hỏi theo đúng chủ đề cần theo dõi.",
            "Mở rộng phạm vi ngày hoặc crawl thêm nguồn liên quan trực tiếp.",
        ]
    return clean_answer, key_points[:5], next_steps[:4]


def _topic_terms(topics: list[Topic]) -> list[str]:
    terms: list[str] = []
    for topic in topics[:3]:
        seeds = [topic.name or "", topic.main_keyword or ""]
        for raw in seeds:
            for tk in query_terms(raw):
                if tk not in terms:
                    terms.append(tk)
    return terms[:18]


def _topic_relevance_ok(text: str, topic_terms: list[str]) -> bool:
    if not topic_terms:
        return True
    folded = _fold(text or "")
    hits = sum(1 for t in topic_terms if t in folded)
    return hits >= 1


@router.post("/query", response_model=RagChatResponse)
async def ask_rag_chat(
    payload: RagChatRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    question = payload.question.strip()
    rw = _rewrite_query_vi(question)
    terms = _tokens(rw)
    folded_rw = _fold(rw)
    days = max(1, min(90, int(payload.days or 14)))
    cap = max(3, min(20, int(payload.limit or 8)))
    max_pool = 80
    scope = (payload.platform_scope or "both").lower().strip()
    if scope not in ("news", "social", "both"):
        scope = "both"
    cutoff = datetime.utcnow() - timedelta(days=days)
    allow_gk = bool(payload.allow_general_knowledge)
    generic_risk_question = any(
        word in _fold(question)
        for word in [
            "rui ro", "khung hoang", "tieu cuc", "can chu y", "hom nay", "24h", "bua", "bữa nay", "bua nay"
        ]
    )
    detail = (payload.detail_level or "normal").lower()
    if detail not in ("compact", "normal", "detailed"):
        detail = "normal"

    topic_query = db.query(Topic).filter(Topic.user_id == current_user.id, Topic.is_active == True)
    if payload.topic_id:
        topic_query = topic_query.filter(Topic.id == payload.topic_id)
    topics = topic_query.all()
    topic_ids = [t.id for t in topics]
    active_topic_terms = _topic_terms(topics) if payload.topic_id else []

    raw: list[RagEvidence] = []
    score_debug_rows: list[dict[str, Any]] = []

    source_filter = (payload.source_filter or "").strip().lower()
    severity_filter = (payload.severity_filter or "").strip().upper()

    if topic_ids and scope in ("news", "both"):
        articles = (
            db.query(NewsArticle)
            .filter(
                NewsArticle.topic_id.in_(topic_ids),
                NewsArticle.created_at >= cutoff,
            )
            .order_by(NewsArticle.created_at.desc())
            .limit(max_pool)
            .all()
        )
        for article in articles:
            text = f"{article.title or ''}. {article.summary or ''}. {article.content or ''}"
            score, det = score_text_lexical(text, terms)
            if score <= 0:
                continue
            if not passes_lexical_intent_gates(folded_rw, text):
                continue
            if payload.topic_id and not _topic_relevance_ok(text, active_topic_terms):
                continue
            if payload.include_debug:
                score_debug_rows.append(
                    {
                        "type": "article",
                        "title": (article.title or "")[:120],
                        "score": score,
                        "breakdown": det,
                    }
                )
            raw.append(
                RagEvidence(
                    type="article",
                    title=article.title or "Bài báo",
                    source=article.source,
                    source_url=article.source_url,
                    snippet=_snippet(text, terms, max_len=320),
                    score=round(score, 4),
                    created_at=article.created_at,
                )
            )

        comments = (
            db.query(Comment)
            .join(NewsArticle)
            .filter(NewsArticle.topic_id.in_(topic_ids), NewsArticle.created_at >= cutoff)
            .order_by(Comment.created_at.desc(), Comment.id.desc())
            .limit(max_pool)
            .all()
        )
        for comment in comments:
            text = f"{comment.comment_text or ''}"
            score, det = score_text_lexical(text, terms)
            if score <= 0:
                continue
            if not passes_lexical_intent_gates(folded_rw, text):
                continue
            if payload.topic_id and not _topic_relevance_ok(text, active_topic_terms):
                continue
            fs = round(score * 0.9, 4)
            if payload.include_debug:
                score_debug_rows.append(
                    {
                        "type": "comment",
                        "title": (comment.article.title if comment.article else "")[:120],
                        "score": fs,
                        "breakdown": det,
                    }
                )
            title = comment.article.title if comment.article else "Bình luận"
            raw.append(
                RagEvidence(
                    type="comment",
                    title=title or "Bình luận",
                    source=comment.source,
                    source_url=comment.article_url,
                    snippet=_snippet(text, terms, max_len=220),
                    score=fs,
                    created_at=comment.created_at,
                )
            )

    if scope in ("social", "both"):
        social_posts = (
            db.query(MonitoredPost)
            .join(MonitoredPage)
            .filter(MonitoredPage.user_id == current_user.id, MonitoredPost.created_at >= cutoff)
            .order_by(MonitoredPost.created_at.desc())
            .limit(max_pool)
            .all()
        )
        for post in social_posts:
            page_name = post.page.name if post.page else "Nguồn mạng xã hội"
            if source_filter and source_filter not in (page_name or "").lower():
                continue
            if severity_filter and severity_filter in {"HIGH", "CRITICAL"} and str(post.risk_level or "").upper() not in {"HIGH", "CRITICAL"}:
                continue
            text = f"{page_name}. {post.content_text or ''}. Sentiment {post.sentiment or ''}. Risk {post.risk_level or ''}."
            score, det = score_text_lexical(text, terms)
            if generic_risk_question and ((post.sentiment or "") == "negative" or (str(post.risk_level or "").upper() in {"HIGH", "CRITICAL"})):
                score = max(score, 0.45)
            if score <= 0:
                continue
            if not passes_lexical_intent_gates(folded_rw, text):
                continue
            if payload.topic_id and not _topic_relevance_ok(text, active_topic_terms):
                continue
            fs = round(score * 0.95, 4)
            if payload.include_debug:
                score_debug_rows.append(
                    {
                        "type": "social_post",
                        "title": f"{page_name} post {post.id}",
                        "score": fs,
                        "breakdown": det,
                    }
                )
            raw.append(
                RagEvidence(
                    type="social_post",
                    title=f"Bài social từ {page_name}",
                    source=page_name,
                    source_url=f"/monitor/{post.page_id}/posts/{post.id}",
                    snippet=_snippet(text, terms, max_len=300),
                    score=fs,
                    created_at=post.created_at,
                )
            )

        social_comments = (
            db.query(PageComment)
            .join(MonitoredPost)
            .join(MonitoredPage)
            .filter(MonitoredPage.user_id == current_user.id, PageComment.created_at >= cutoff)
            .order_by(PageComment.created_at.desc(), PageComment.id.desc())
            .limit(max_pool)
            .all()
        )
        for comment in social_comments:
            text = comment.comment_text or ""
            score, det = score_text_lexical(text, terms)
            if generic_risk_question and (comment.sentiment or "") == "negative":
                score = max(score, 0.38)
            if score <= 0:
                continue
            if not passes_lexical_intent_gates(folded_rw, text):
                continue
            if payload.topic_id and not _topic_relevance_ok(text, active_topic_terms):
                continue
            post = comment.post
            page_name = post.page.name if post and post.page else "Nguồn mạng xã hội"
            fs = round(score * 0.88, 4)
            if payload.include_debug:
                score_debug_rows.append(
                    {
                        "type": "social_comment",
                        "title": f"{page_name} cmt {comment.id}",
                        "score": fs,
                        "breakdown": det,
                    }
                )
            raw.append(
                RagEvidence(
                    type="social_comment",
                    title=f"Bình luận social tại {page_name}",
                    source=page_name,
                    source_url=f"/monitor/{post.page_id}/posts/{post.id}" if post else None,
                    snippet=_snippet(text, terms, max_len=220),
                    score=fs,
                    created_at=comment.created_at,
                )
            )

    raw.sort(key=lambda x: x.score, reverse=True)

    if payload.alert_id:
        alert_row = db.query(Alert).filter(Alert.id == payload.alert_id).first()
        if alert_row and ((alert_row.user_id == current_user.id) or (alert_row.topic_id in topic_ids if topic_ids else True)):
            raw.insert(
                0,
                RagEvidence(
                    type="alert",
                    title=f"Cảnh báo #{alert_row.id}",
                    source="alert",
                    source_url="/alerts",
                    snippet=(alert_row.message or "")[:300],
                    score=0.95,
                    created_at=alert_row.created_at,
                ),
            )
    if interest_rate_query_intent(folded_rw):
        raw = filter_score_margin(raw, top_ratio=0.72, min_abs=0.22)
    else:
        raw = filter_score_margin(raw, top_ratio=0.58, min_abs=0.1)
    n_raw = len(raw)
    deduped, url_drop = dedupe_by_url(raw)
    pre = deduped[:max_pool]
    div = _diversify_evidences(pre, min(cap, 8))
    evidences = _assign_ref_ids(div)

    rs = _build_retrieval_summary(
        terms=terms,
        days=days,
        raw_n=n_raw,
        dedup_n=len(deduped),
        url_drop=url_drop,
        final_n=len(evidences),
    )
    rs["lexical_intent"] = {"interest_rate_query": interest_rate_query_intent(folded_rw)}

    dbg: dict[str, Any] | None = None
    if payload.include_debug:
        dbg = {
            "rewritten_query": rw,
            "lexical_terms": terms[:16],
            "candidates_in_pool": n_raw,
            "after_url_dedup": len(deduped),
            "url_duplicate_collapsed": url_drop,
            "diversified_count": len(evidences),
            "vague_question": _is_vague(question),
            "score_samples": score_debug_rows[:24],
        }

    vague = _is_vague(question)
    need_clarify = vague
    conv = _conv_context(payload.history)

    clarify_text = ""
    if vague:
        clarify_text = (
            "*(Câu hỏi tương đối rộng — dưới đây là tóm tắt theo bằng chứng tìm được. "
            "Bạn cũng có thể bấm gợi ý để hỏi sát hơn.)*\n\n"
        )

    grounding: str
    if not evidences:
        grounding = "no_data"
    elif evidences[0].score < 0.2:
        grounding = "partial"
    else:
        grounding = "grounded" if evidences[0].score >= 0.32 and len(evidences) >= 2 else "partial"

    if not evidences and not allow_gk:
        answer = "Mình chưa có đủ dữ liệu liên quan trực tiếp trong phạm vi hiện tại để trả lời chắc chắn."
        key_points = [
            "Chưa tìm thấy bằng chứng khớp tốt với câu hỏi trong dữ liệu đã crawl.",
            "Kết quả hiện có chưa đủ độ liên quan để kết luận an toàn.",
        ]
        next_steps = [
            "Chọn đúng chủ đề cần hỏi hoặc bổ sung từ khóa cụ thể hơn.",
            "Mở rộng thời gian tìm kiếm (ví dụ 14-30 ngày).",
            "Crawl thêm bài và bình luận cho chủ đề đang quan tâm.",
        ]
        return RagChatResponse(
            answer=answer,
            confidence="thấp",
            key_points=key_points,
            recommended_next_steps=next_steps,
            needs_more_data=True,
            evidences=[],
            grounding=grounding,
            needs_clarification=need_clarify,
            suggested_clarifications=_clarify_presets(),
            suggested_actions=_action_presets(),
            rewritten_query=rw,
            llm_used=False,
            llm_error=None,
            retrieval_debug=dbg if payload.include_debug else None,
            retrieval_summary=rs if payload.include_debug else {},
            answer_blocks={
                "quick_conclusion": ["Không tìm thấy dữ liệu nội bộ phù hợp trong phạm vi hiện tại."],
                "why": ["Không có bản ghi khớp theo từ khóa và bộ lọc."],
                "next_actions": ["Mở rộng thời gian hoặc bỏ bớt filter nguồn.", "Chạy crawl/monitor cho chủ đề liên quan."],
                "evidence": [],
                "confidence": {"level": "thấp", "reason": "Không có bằng chứng nội bộ."},
            },
        )

    if not evidences and allow_gk:
        gk_text, gk_meta = generate_rag_answer_grounded(
            rw,
            [],
            allow_general_knowledge=True,
            detail_level=detail,
            conversation_context=conv,
        )
        gk_ans = clarify_text + (gk_text or "*(LLM không phản hồi — bật API hoặc thử lại.)*")
        clean_ans, key_points, next_steps = _extract_public_sections(gk_ans, {}, [])
        return RagChatResponse(
            answer=clean_ans,
            confidence="thấp",
            key_points=key_points,
            recommended_next_steps=next_steps,
            needs_more_data=True,
            evidences=[],
            grounding="no_data",
            answer_mode="general" if gk_meta.get("answer_mode") == "general" else "internal",
            needs_clarification=need_clarify,
            suggested_clarifications=_clarify_presets() if need_clarify else [],
            suggested_actions=_action_presets(),
            suggested_questions=[
                "Tóm tắt tín hiệu rủi ro 7 ngày từ dữ liệu THT Solutions",
                "Bài/comment tiêu cực cần chú ý",
            ],
            llm_used=bool(gk_meta.get("ai_available") and gk_text),
            llm_error=None,
            retrieval_debug=dbg if payload.include_debug else None,
            retrieval_summary=rs if payload.include_debug else {},
            rewritten_query=rw,
        )

    ctx_blocks = [_evidence_to_block(e) for e in evidences]

    llm_text, meta = generate_rag_answer_grounded(
        rw,
        ctx_blocks,
        allow_general_knowledge=allow_gk,
        detail_level=detail,
        conversation_context=conv,
    )
    mode = "general" if meta.get("answer_mode") == "general" else "internal"
    llm_err = meta.get("ai_error_code")
    if not meta.get("ai_available") and not llm_text:
        llm_err = llm_err or "llm_unavailable"

    if llm_text and clarify_text:
        final_answer = clarify_text + llm_text
    else:
        final_answer = llm_text or ""

    if not llm_text:
        fb = _fallback_structured_answer(
            question,
            evidences,
            reason=meta.get("ai_error_code") or "LLM tạm không phản hồi; xem bảng nguồn dưới đây.",
            detail_level=detail,
        )
        final_answer = (clarify_text if vague else "") + fb
        rule, _conf = _build_rule_answer(rw, evidences)
        if len(final_answer) < 80 or "**TL;DR" not in final_answer:
            final_answer = (clarify_text if vague else "") + f"**TL;DR:**\n{rule}\n**Chi tiết** xem từng mục [1].. trong phần Nguồn bên dưới (thời gian, link nếu có)."

    confidence = "cao" if evidences[0].score >= 0.5 and len(evidences) >= 3 else (
        "trung bình" if evidences[0].score >= 0.25 else "thấp"
    )
    if len(evidences) < 2 or evidences[0].score < 0.3:
        confidence = "thấp"

    if not llm_text and evidences and grounding == "grounded":
        grounding = "partial"

    sq = [
        "Chủ đề nào đang có tín hiệu tiêu cực đáng chú ý (theo bình luận 7 ngày)?",
        "Bài hoặc post nào có tương tác tiêu cực/ rủi ro cao nhất trong dữ liệu đã crawl?",
        "Nguồn nào xuất hiện nhiều trong các trích dẫn (news vs social)?",
    ]

    clean_answer, key_points, next_steps = _extract_public_sections(final_answer, _build_structured_blocks(final_answer, evidences, confidence), evidences)
    weak_relevance = (not evidences) or evidences[0].score < 0.25
    if weak_relevance:
        clean_answer = "Hiện chưa đủ dữ liệu liên quan trực tiếp để trả lời thật chắc chắn cho câu hỏi này."
        key_points = [
            "Các bản ghi tìm được có độ liên quan thấp với câu hỏi.",
            "Cần bổ sung thêm dữ liệu cùng chủ đề để kết luận đáng tin cậy.",
        ]
        next_steps = [
            "Chọn/chốt lại đúng chủ đề đang hỏi.",
            "Crawl thêm bài và bình luận trong 7-30 ngày gần nhất.",
            "Hỏi lại bằng từ khóa cụ thể hơn theo đúng ngữ cảnh.",
        ]
    return RagChatResponse(
        answer=clean_answer,
        confidence=confidence,
        key_points=key_points,
        recommended_next_steps=next_steps,
        needs_more_data=weak_relevance,
        evidences=evidences if payload.include_debug else [],
        suggested_questions=sq,
        grounding=grounding,
        answer_mode=mode,
        needs_clarification=need_clarify,
        suggested_clarifications=_clarify_presets() if need_clarify else [],
        suggested_actions=_action_presets(),
        llm_used=bool(meta.get("ai_available") and llm_text),
        llm_error=None,
        retrieval_debug=dbg if payload.include_debug else None,
        retrieval_summary=rs if payload.include_debug else {},
        rewritten_query=rw,
        answer_blocks=_build_structured_blocks(clean_answer, evidences, confidence),
    )
