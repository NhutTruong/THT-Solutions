"""
Phân tích chẩn đoán cho cảnh báo nóng gắn bài giám sát (comment đã crawl).
Kết hợp lọc spam nhẹ, lấy mẫu phân tầng, gợi ý từ khóa + LLM (Gemini nếu có).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from backend.models import HeatAlertInsight, MonitoredPage, MonitoredPost, PageComment
from backend.schemas import HeatAlertInsightOut, HeatInsightTheme
from backend.services.llm_service import _gemini_generate

logger = logging.getLogger(__name__)

CACHE_TTL = timedelta(hours=6)
MIN_POOL_FOR_INSIGHT = 4
MIN_ANALYZED_FOR_CONFIDENCE = 8
MIN_POOL_FOR_MEDIUM_CONF = 25

_VI_STOP = frozenset(
    """
    và có là của để trong với một cho không đã được thì cái nó con gì mà này kia khi còn bị cũng lại nếu rất quá vì lên
    như thế anh chị em à ừ ờ á ha uhm um ok okie hehe haha lol wtf
    """.split()
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def redact_sensitive_text(text: str, max_len: int = 180) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    s = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email]", s)
    s = re.sub(r"(?:\+84|0)(?:\s*\d){9,10}\b", "[số điện thoại]", s)
    s = re.sub(r"https?://\S+", "[liên kết]", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def _tokenize_vi(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", (text or "").lower())
    return [x for x in re.findall(r"[\wÀ-ỹ]{3,}", t, flags=re.UNICODE) if x not in _VI_STOP]


def _comment_engagement(c: PageComment) -> int:
    return int(c.like_count or 0) * 3 + int(c.reply_count or 0)


def comment_looks_like_spam(c: PageComment) -> bool:
    raw = (c.comment_text or "").strip()
    if len(raw) < 10:
        return True
    letters = sum(1 for ch in raw if ch.isalpha())
    if len(set(raw.replace(" ", ""))) <= 4 and len(raw) > 30:
        return True
    if len(raw) >= 16 and letters / max(1, len(raw)) < 0.12:
        return True
    if len(raw) >= 40:
        chunk = raw[: min(24, len(raw) // 2)]
        fc = chunk * ((len(raw) // max(1, len(chunk))) + 1)
        if fc[: len(raw)] == raw:
            return True
    link_only = len(re.findall(r"https?://", raw)) >= 2 and letters < 12
    if link_only:
        return True
    return False


def _window_cutoff(window_days: int) -> datetime:
    return _utcnow() - timedelta(days=max(1, min(365, window_days)))


def fetch_comment_pool(db: Session, post_id: int, *, window_days: int) -> tuple[list[PageComment], datetime]:
    cutoff = _window_cutoff(window_days)
    q = (
        db.query(PageComment)
        .filter(PageComment.post_id == post_id)
        .filter((PageComment.created_at.is_(None)) | (PageComment.created_at >= cutoff))
    )
    return q.all(), cutoff


def stratified_comment_sample(rows: Iterable[PageComment], *, max_total: int = 44) -> list[PageComment]:
    usable = [c for c in rows if not comment_looks_like_spam(c)]
    neg = [c for c in usable if (c.sentiment or "").lower() == "negative"]
    neu = [c for c in usable if (c.sentiment or "").lower() == "neutral"]
    pos = [c for c in usable if (c.sentiment or "").lower() == "positive"]
    misc = [c for c in usable if c not in neg and c not in neu and c not in pos]

    def sort_eng(cs: list[PageComment]) -> list[PageComment]:
        return sorted(cs, key=_comment_engagement, reverse=True)

    neg, neu, pos, misc = map(sort_eng, (neg, neu, pos, misc))
    quotas = {"neg": 18, "neu": 12, "pos": 10, "misc": 4}
    out: list[PageComment] = []
    buckets = [(neg, "neg"), (neu, "neu"), (pos, "pos"), (misc, "misc")]
    for _round in range(20):
        if len(out) >= max_total:
            break
        progressed = False
        for lst, key in buckets:
            if len(out) >= max_total:
                break
            cap = quotas[key]
            taken = sum(1 for x in out if x in lst)
            if taken < cap and lst:
                nxt = next((x for x in lst if x not in out), None)
                if nxt:
                    out.append(nxt)
                    progressed = True
        if not progressed:
            for lst, _ in buckets:
                for x in lst:
                    if len(out) >= max_total:
                        break
                    if x not in out:
                        out.append(x)
    return out[:max_total]


def sample_fingerprint(comment_ids: list[int]) -> str:
    blob = "|".join(str(i) for i in sorted(comment_ids)).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _infer_confidence(analyzed_n: int, pool_n: int) -> str:
    if analyzed_n < MIN_ANALYZED_FOR_CONFIDENCE or pool_n < MIN_POOL_FOR_INSIGHT + 4:
        return "low"
    if pool_n >= MIN_POOL_FOR_MEDIUM_CONF and analyzed_n >= 20:
        return "high"
    return "medium"


def _themes_from_keyword_salience(
    comments: list[PageComment], *, polarity: str, topk: int = 4
) -> tuple[list[dict[str, Any]], Optional[str]]:
    rows = [
        c
        for c in comments
        if polarity == "any" or str(c.sentiment or "").lower() == polarity
    ]
    if polarity == "positive" and not rows:
        return [], "Chưa đủ bình luận tích cực trong mẫu để nhận diện điểm được khen lặp lại."
    corpus = Counter()
    by_token: dict[str, list[str]] = {}
    for c in rows:
        toks = _tokenize_vi(c.comment_text or "")
        seen = set()
        for tok in set(toks):
            if tok in seen:
                continue
            seen.add(tok)
            corpus[tok] += 1
            by_token.setdefault(tok, []).append(redact_sensitive_text(c.comment_text or "", 140))
    out: list[dict[str, Any]] = []
    for tok, cnt in corpus.most_common(topk * 4):
        if len(out) >= topk:
            break
        if cnt < 2 and len(rows) > 12 and len(out) > 0:
            continue
        share = cnt / max(1, len(rows))
        label = f"ước ~{int(round(share * 100))}% mẫu {('tiêu cực' if polarity == 'negative' else ('tích cực/trung tính' if polarity != 'any' else 'liên quan'))}"
        snips = [s for s in by_token.get(tok, [])[:2] if s]
        phrase = tok.replace("_", " ")
        out.append(
            {
                "theme": phrase,
                "approx_freq_label": label,
                "snippets": snips,
            }
        )
    if polarity == "positive":
        if not rows:
            return [], "Chưa đủ bình luận tích cực trong mẫu để nhận diện điểm được khen lặp lại."
        if rows and not out:
            return [], "Có bình luận tích cực nhưng chưa thấy chủ đề lặp lại rõ trong mẫu."
    return out, None


def _heuristic_hypothesis(pool_n: int, analyzed_n: int, neg_n: int, window_days: int) -> str:
    share = neg_n / max(1, analyzed_n)
    pct = int(round(share * 100))
    return (
        f"Phần lớn bình luận trong mẫu được chọn có sắc thái tiêu cực (~{pct}% tiêu cực trong {analyzed_n} bình luận); "
        f"có thể phản ánh phản ứng không thuận từ cộng đồng trong cửa sổ {window_days} ngày "
        f"— không suy ra nguyên nhân cụ thể. (Tổng sau lọc spam nhẹ trong DB: ~{pool_n} bình luận.)"
    )


DEFAULT_NEXT_STEPS = [
    "Viết một bình luận ghim ngắn để làm rõ chỗ có thể bị hiểu nhầm (tránh tranh luận dài trong chuỗi).",
    "Bổ sung nguồn/đường dẫn tham khảo ở mô tả hoặc bình luận ghim nếu nội dung có tính thông tin.",
    "Điều chỉnh tiêu đề thumbnail hoặc mở đầu clip để giảm nghĩa suy đoán không mong muốn.",
    "Làm thêm một clip FAQ 30–90s nhằm đáp các lập luận lặp lại nhất trong mẫu.",
    "Thu thập thêm comment sau 24–48h rồi chạy lại phân tích để xem xu hướng có chững không.",
]


def _extract_json_object(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    blob = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", blob, re.I)
    if fence:
        blob = fence.group(1).strip()
    try:
        data = json.loads(blob)
        return data if isinstance(data, dict) else None
    except Exception:
        m = re.search(r"\{[\s\S]*\}\s*", blob)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
            return data if isinstance(data, dict) else None
        except Exception:
            return None


def _llm_prompt(
    *,
    window_days: int,
    sample_note: str,
    neg_comments: list[str],
    pos_comments: list[str],
    neu_comments: list[str],
    hints_neg: list[dict[str, Any]],
    hints_pos: list[dict[str, Any]],
) -> str:
    return f"""Bạn là trợ lý cho đội vận hành/truyền thông Việt Nam. Nhiệm vụ: trả JSON (UTF-8) DUY NHẤT một object, không markdown.

Bối cảnh: Người dùng có cảnh báo nhiệt về một video/post. Dưới đây là mẫu bình luận đã lọc spam nhẹ, phân tầng theo sentiment.
{sample_note}

YÊU CẦU NGÔN NGỮ:
- Viết TIẾNG VIỆT, thận trọng: luôn dùng các từ như \"có thể\", \"gợi ý\", \"xu hướng trong mẫu\"; không được khẳng định tuyệt đối hay đổ lỗi creator.
- main_hypothesis: 1 đoạn 2–4 câu như báo kỹ thuật.
- evidence_themes: 2–4 chủ đề về các lý do/nguyên nhân mà NGƯỜI XEM thường nhắc (không chẩn đoán tâm lý cụ thể). Mỗi mục gồm theme (ngắn), approx_freq_label (ước tính trong mẫu), snippets (mảng chuỗi, tối đa 3, mỗi chuỗi ≤ 140 ký tự, đã đổi email/số điện thoại/URL thành placeholder nếu có).
- positives: 1–3 điểm cộng/ngắt nghỉ trung lập có giá trị nếu mẫu cho phép; nếu thật không có, trả positives rỗng.
- next_steps: 3–5 hành độnh cụ thể, có thứ tự; tránh slogan marketing.

Gợi ý chủ đề (tự do sửa, không copy máy móc):
Từ tiêu cực khả dĩ (từ tần suất từ khóa thô): {json.dumps([h.get("theme") for h in hints_neg], ensure_ascii=False)}
Điểm tốt khả dĩ (từ khóa dương/trung trong mẫu): {json.dumps([h.get("theme") for h in hints_pos], ensure_ascii=False)}

Định dạng JSON mong muốn:
{{
  "main_hypothesis": "...",
  "evidence_themes": [
    {{ "theme": "...", "approx_freq_label": "...", "snippets": ["..."] }}
  ],
  "positives": [],
  "next_steps": ["..."]
}}

NEGATIVE_LINES (ảnh danh — không được suy luận hành động gây hại, không tái đăng username):
{json.dumps(neg_comments, ensure_ascii=False)}

NEUTRAL_LINES:
{json.dumps(neu_comments, ensure_ascii=False)}

POSITIVE_LINES:
{json.dumps(pos_comments, ensure_ascii=False)}
"""


def _compact_theme_dicts(items: Any, *, limit: int, snippet_cap: int) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for it in items:
        if limit <= 0:
            break
        if not isinstance(it, dict):
            continue
        theme = str(it.get("theme") or "").strip()
        if not theme:
            continue
        apr = str(it.get("approx_freq_label") or "").strip()
        sns: list[str] = []
        for s in it.get("snippets") if isinstance(it.get("snippets"), list) else []:
            t = redact_sensitive_text(str(s), snippet_cap)
            if t:
                sns.append(t)
                if len(sns) >= 3:
                    break
        out.append({"theme": theme[:200], "approx_freq_label": apr[:120], "snippets": sns})
        limit -= 1
    return out


def build_insight_payload(
    *,
    window_days: int,
    analyzed: list[PageComment],
    pool_n: int,
    cutoff: datetime,
    use_llm: bool,
) -> tuple[dict[str, Any], str]:
    """
    Trả (payload_internal, llm_generation_state_fragment)
    Fragment: 'parsed' | 'failed' | 'skipped'
    """
    cutoff_vn = cutoff.astimezone(timezone.utc)
    analyzed_n = len(analyzed)
    neg_n = sum(1 for c in analyzed if str(c.sentiment or "").lower() == "negative")
    base_note = (
        f"Dựa trên {analyzed_n}/{pool_n} bình luận sau lọc spam trong cửa sổ {window_days} ngày "
        f"(đến mốc UTC ~{cutoff_vn.strftime('%Y-%m-%d %H:%M')})."
    )
    hints_neg, _ = _themes_from_keyword_salience(analyzed, polarity="negative", topk=6)
    hints_pos_raw, gap_pos_kw = _themes_from_keyword_salience(analyzed, polarity="positive", topk=4)
    neu_for_pos, _ = _themes_from_keyword_salience(analyzed, polarity="neutral", topk=3)

    heuristic_pos = (hints_pos_raw or [])[:2] + (neu_for_pos or [])[:2]
    heuristic_pos_compact = heuristic_pos[:3]
    positives_gap = gap_pos_kw
    if heuristic_pos_compact:
        positives_gap = None
    elif not positives_gap:
        positives_gap = "Chưa đủ bình luận tích cực/thiên về góp ý trong mẫu để bóc chủ đề lặp lại một cách an toàn."

    def _lines(sel: list[PageComment]) -> list[str]:
        out = []
        for c in sorted(sel, key=_comment_engagement, reverse=True)[:28]:
            t = redact_sensitive_text(c.comment_text or "")
            if t:
                out.append(t)
        return out

    neg_sel = [c for c in analyzed if str(c.sentiment or "").lower() == "negative"]
    pos_sel = [c for c in analyzed if str(c.sentiment or "").lower() == "positive"]
    neu_sel = [c for c in analyzed if str(c.sentiment or "").lower() == "neutral"]

    payload: dict[str, Any] = {
        "main_hypothesis": _heuristic_hypothesis(pool_n, analyzed_n, neg_n, window_days),
        "evidence_themes": hints_neg[:4],
        "positives": heuristic_pos_compact,
        "positives_gap_reason": positives_gap,
        "next_steps": list(DEFAULT_NEXT_STEPS[:5]),
        "sample_note": base_note,
        "confidence": _infer_confidence(analyzed_n, pool_n),
    }

    frag = "skipped"
    if use_llm:
        frag = "failed"
        prompt = _llm_prompt(
            window_days=window_days,
            sample_note=base_note,
            neg_comments=_lines(neg_sel),
            pos_comments=_lines(pos_sel),
            neu_comments=_lines(neu_sel),
            hints_neg=hints_neg,
            hints_pos=hints_pos_raw + neu_for_pos,
        )
        raw_txt = _gemini_generate(prompt)
        parsed = _extract_json_object(raw_txt or "") if raw_txt else None
        if isinstance(parsed, dict):
            hypo = redact_sensitive_text(str(parsed.get("main_hypothesis") or ""), 900)
            if hypo:
                payload["main_hypothesis"] = hypo
            ev = _compact_theme_dicts(parsed.get("evidence_themes"), limit=4, snippet_cap=140)
            if ev:
                payload["evidence_themes"] = ev
            pos = _compact_theme_dicts(parsed.get("positives"), limit=3, snippet_cap=140)
            if pos:
                payload["positives"] = pos
                payload["positives_gap_reason"] = None
            steps = parsed.get("next_steps") if isinstance(parsed.get("next_steps"), list) else []
            clamped_steps = [redact_sensitive_text(str(s), 220) for s in steps][:5]
            clamped_steps = [s for s in clamped_steps if s]
            if clamped_steps:
                payload["next_steps"] = clamped_steps
            frag = "parsed"
    return payload, frag


def insight_payload_public_view(payload: dict[str, Any]) -> dict[str, Any]:
    """Bản trả FE (loại các key nội bộ nếu sau này mở rộng)."""
    return dict(payload)


def diagnose_preview_line(main_hypothesis: str, max_chars: int = 200) -> str:
    t = " ".join((main_hypothesis or "").strip().split())
    if len(t) <= max_chars:
        return t
    return t[: max_chars - 1].rstrip() + "…"


def batch_diagnostic_previews(db: Session, user_id: int, post_ids: list[int]) -> dict[int, str]:
    uniq = sorted({int(p) for p in post_ids if p})
    if not uniq:
        return {}
    rows = (
        db.query(HeatAlertInsight)
        .filter(HeatAlertInsight.user_id == user_id, HeatAlertInsight.monitored_post_id.in_(uniq))
        .order_by(HeatAlertInsight.updated_at.desc())
        .all()
    )
    out: dict[int, str] = {}
    for r in rows:
        pid = int(r.monitored_post_id)
        if pid in out:
            continue
        try:
            data = json.loads(r.payload_json or "{}")
        except Exception:
            continue
        hyp = str(data.get("main_hypothesis") or "").strip()
        if hyp:
            out[pid] = diagnose_preview_line(hyp)
    return out


def verify_post_owned(db: Session, user_id: int, post_id: int) -> Optional[MonitoredPost]:
    return (
        db.query(MonitoredPost)
        .join(MonitoredPage, MonitoredPost.page_id == MonitoredPage.id)
        .filter(MonitoredPage.user_id == user_id, MonitoredPost.id == post_id)
        .first()
    )


def get_heat_alert_insight(
    db: Session,
    *,
    user_id: int,
    post_id: int,
    window_days: int = 7,
    refresh: bool = False,
    alert_id: Optional[int] = None,
) -> HeatAlertInsightOut:
    now = _utcnow()
    if not verify_post_owned(db, user_id, post_id):
        return HeatAlertInsightOut(
            status="error",
            generation_state="live",
            error_detail="Không tìm thấy bài giám sát hoặc không thuộc tài khoản.",
        )

    raw_pool, cutoff = fetch_comment_pool(db, post_id, window_days=window_days)
    pool_usable = [c for c in raw_pool if not comment_looks_like_spam(c)]
    pool_n = len(pool_usable)
    if pool_n < MIN_POOL_FOR_INSIGHT:
        return HeatAlertInsightOut(
            status="insufficient_data",
            generation_state="live",
            confidence="low",
            sample_note=f"Chỉ có {pool_n} bình luận sau lọc spam trong cửa sổ {window_days} ngày — cần thêm dữ liệu crawl để đọc chủ đề.",
            positives_gap_reason="Chưa đủ bình luận trong mẫu để tách được điểm tốt rõ ràng.",
            main_hypothesis=(
                "Dữ liệu bình luận trong khung thời gian này còn mỏng — có thể chưa phản ánh đầy đủ phản hồi cộng đồng. "
                "Gợi ý chờ đồng bộ thêm hoặc mở rộng cửa sổ ngày nếu hợp lý."
            ),
        )

    analyzed = stratified_comment_sample(pool_usable, max_total=44)
    fp = sample_fingerprint([int(c.id) for c in analyzed])

    wd = max(1, min(365, int(window_days)))
    row = (
        db.query(HeatAlertInsight)
        .filter(
            HeatAlertInsight.user_id == user_id,
            HeatAlertInsight.monitored_post_id == post_id,
            HeatAlertInsight.window_days == wd,
        )
        .first()
    )

    ttl_ok = bool(
        row
        and row.updated_at
        and isinstance(row.updated_at, datetime)
        and (now - _utc_aware(row.updated_at)) < CACHE_TTL
    )

    if row and not refresh and ttl_ok:
        try:
            payload = json.loads(row.payload_json)
        except Exception:
            payload = {}
        vw = insight_payload_public_view(payload)
        return HeatAlertInsightOut(
            status="ok",
            generation_state="fresh_cache",
            cached=True,
            stale=False,
            confidence=str(vw.get("confidence") or "medium"),
            sample_note=str(vw.get("sample_note") or ""),
            main_hypothesis=str(vw.get("main_hypothesis") or ""),
            evidence_themes=[HeatInsightTheme.model_validate(x) for x in (vw.get("evidence_themes") or []) if isinstance(x, dict)],
            positives=[HeatInsightTheme.model_validate(x) for x in (vw.get("positives") or []) if isinstance(x, dict)],
            positives_gap_reason=vw.get("positives_gap_reason"),
            next_steps=list(vw.get("next_steps") or []) if isinstance(vw.get("next_steps"), list) else [],
            updated_at=row.updated_at,
        )

    if row and not refresh and not ttl_ok:
        try:
            payload = json.loads(row.payload_json)
        except Exception:
            payload = {}
        vw = insight_payload_public_view(payload)
        return HeatAlertInsightOut(
            status="ok",
            generation_state="stale_cache",
            cached=True,
            stale=True,
            confidence=str(vw.get("confidence") or "medium"),
            sample_note=str(vw.get("sample_note") or ""),
            main_hypothesis=str(vw.get("main_hypothesis") or ""),
            evidence_themes=[HeatInsightTheme.model_validate(x) for x in (vw.get("evidence_themes") or []) if isinstance(x, dict)],
            positives=[HeatInsightTheme.model_validate(x) for x in (vw.get("positives") or []) if isinstance(x, dict)],
            positives_gap_reason=vw.get("positives_gap_reason"),
            next_steps=list(vw.get("next_steps") or []) if isinstance(vw.get("next_steps"), list) else [],
            updated_at=row.updated_at,
        )

    payload, llm_frag = build_insight_payload(
        window_days=wd,
        analyzed=analyzed,
        pool_n=pool_n,
        cutoff=cutoff,
        use_llm=True,
    )
    vw = insight_payload_public_view(payload)
    gen_state = "live" if llm_frag == "parsed" else "heuristic_live"

    if row:
        row.payload_json = json.dumps(payload, ensure_ascii=False)
        row.sample_analyzed_count = len(analyzed)
        row.sample_pool_count = pool_n
        row.sample_comment_fingerprint = fp
        row.alert_id = alert_id or row.alert_id
        row.updated_at = now
        row.payload_version = 1
        db.commit()
        db.refresh(row)
        ua = row.updated_at
    else:
        nrow = HeatAlertInsight(
            user_id=user_id,
            alert_id=alert_id,
            monitored_post_id=post_id,
            window_days=wd,
            sample_analyzed_count=len(analyzed),
            sample_pool_count=pool_n,
            sample_comment_fingerprint=fp,
            payload_json=json.dumps(payload, ensure_ascii=False),
            payload_version=1,
        )
        db.add(nrow)
        db.commit()
        db.refresh(nrow)
        ua = nrow.updated_at

    return HeatAlertInsightOut(
        status="ok",
        generation_state=gen_state,
        cached=False,
        stale=False,
        confidence=str(vw.get("confidence") or "medium"),
        sample_note=str(vw.get("sample_note") or ""),
        main_hypothesis=str(vw.get("main_hypothesis") or ""),
        evidence_themes=[HeatInsightTheme.model_validate(x) for x in (vw.get("evidence_themes") or []) if isinstance(x, dict)],
        positives=[HeatInsightTheme.model_validate(x) for x in (vw.get("positives") or []) if isinstance(x, dict)],
        positives_gap_reason=vw.get("positives_gap_reason"),
        next_steps=list(vw.get("next_steps") or []) if isinstance(vw.get("next_steps"), list) else [],
        updated_at=ua,
    )

