import os
import re
import json
import logging
import time
import threading
from datetime import datetime, timezone
from typing import Any

from backend.config import settings

logger = logging.getLogger(__name__)

_gemini_cb_lock = threading.Lock()
_gemini_cb_open_until_ts: float = 0.0
_gemini_consecutive_429: int = 0

_client = None
_gemini_configured = False
_configured_gemini_key: str | None = None
_no_gemini_key_logged = False
_LLM_METRICS_LOCK = threading.Lock()
_LLM_RUNTIME_METRICS = {
    "llm_quota_429_total": 0,
    "llm_fallback_total": 0,
}


def resolve_gemini_api_key() -> str:
    """Ưu tiên GEMINI_API_KEY, fallback GOOGLE_API_KEY (SDK Google thường dùng tên này)."""
    raw = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    return raw.strip()


def _ensure_gemini_client() -> None:
    """Khởi tạo / làm mới client khi env đổi (sau reload process hoặc khi pytest patch env)."""
    global _client, _gemini_configured, _configured_gemini_key, _no_gemini_key_logged
    global _gemini_consecutive_429, _gemini_cb_open_until_ts
    prev_key = _configured_gemini_key
    key = resolve_gemini_api_key()
    if not key:
        _client = None
        _gemini_configured = False
        _configured_gemini_key = None
        if not _no_gemini_key_logged:
            logger.warning(
                "Chưa cấu GEMINI_API_KEY hay GOOGLE_API_KEY — chức năng LLM dùng rule/fallback."
            )
            _no_gemini_key_logged = True
        return
    if _client is not None and key == _configured_gemini_key:
        return
    try:
        from google import genai

        _client = genai.Client(api_key=key)
        _configured_gemini_key = key
        _gemini_configured = True
        # Đổi API key / project → mở lại circuit breaker (quota cũ không áp vào key mới).
        if prev_key != key:
            with _gemini_cb_lock:
                _gemini_consecutive_429 = 0
                _gemini_cb_open_until_ts = 0.0
    except Exception as e:
        logger.warning("Không khởi tạo được Gemini client: %s", e)
        _client = None
        _gemini_configured = False
        _configured_gemini_key = None


def _gemini_ready() -> bool:
    _ensure_gemini_client()
    return _gemini_configured


def _is_gemini_quota_error(exc: BaseException) -> bool:
    s = str(exc).upper()
    return (
        "429" in str(exc)
        or "RESOURCE_EXHAUSTED" in s
        or ("QUOTA" in s and ("EXCEED" in s or "LIMIT" in s))
        or "RATE_LIMIT" in s.replace("-", "_")
    )


def _parse_retry_delay_seconds(exc: BaseException) -> float | None:
    """Đọc RetryInfo / chuỗi Google — trả số giây chờ (giới hạn hợp lý)."""
    s = str(exc)
    m = re.search(r"retryDelay['\"]?\s*:\s*['\"]?(\d+)", s, re.I)
    if m:
        return min(120.0, max(0.25, float(m.group(1))))
    m = re.search(r"Please retry in ([\d.]+)\s*ms", s, re.I)
    if m:
        return min(120.0, max(0.25, float(m.group(1)) / 1000.0))
    m = re.search(r"retry in ~?\s*([\d.]+)\s*s(?:ec)?", s, re.I)
    if m:
        return min(120.0, max(0.25, float(m.group(1))))
    return None


def _gemini_record_quota_failure() -> None:
    global _gemini_consecutive_429, _gemini_cb_open_until_ts
    thr = max(2, int(getattr(settings, "GEMINI_CIRCUIT_FAILURE_THRESHOLD", 4) or 4))
    sec = max(60, int(getattr(settings, "GEMINI_CIRCUIT_OPEN_SECONDS", 900) or 900))
    with _gemini_cb_lock:
        _gemini_consecutive_429 += 1
        with _LLM_METRICS_LOCK:
            _LLM_RUNTIME_METRICS["llm_quota_429_total"] = int(_LLM_RUNTIME_METRICS.get("llm_quota_429_total", 0)) + 1
        if _gemini_consecutive_429 >= thr:
            _gemini_cb_open_until_ts = time.time() + sec
            logger.warning(
                "Gemini circuit breaker: mở %ss sau %s lỗi quota liên tiếp.",
                sec,
                _gemini_consecutive_429,
            )


def _gemini_record_success() -> None:
    global _gemini_consecutive_429
    with _gemini_cb_lock:
        _gemini_consecutive_429 = 0


def gemini_circuit_open_until_iso() -> str | None:
    """ISO UTC — thời điểm circuit breaker kết thúc (nếu đang mở)."""
    if time.time() >= _gemini_cb_open_until_ts:
        return None
    return (
        datetime.fromtimestamp(_gemini_cb_open_until_ts, tz=timezone.utc)
        .replace(microsecond=0)
        .isoformat()
    )


def gemini_generate_with_meta(prompt: str) -> tuple[str | None, dict[str, Any]]:
    """
    Sinh nội dung Gemini kèm metadata cho API (digest).
    """
    meta: dict[str, Any] = {
        "ai_available": False,
        "ai_error_code": None,
        "next_retry_at_iso": None,
        "ai_rate_limited": False,
        "retry_in_s": None,
    }
    _ensure_gemini_client()
    if not _client:
        meta["ai_error_code"] = "no_api_key"
        return None, meta

    if time.time() < _gemini_cb_open_until_ts:
        meta["ai_error_code"] = "circuit_open"
        meta["ai_rate_limited"] = True
        meta["next_retry_at_iso"] = gemini_circuit_open_until_iso()
        meta["retry_in_s"] = max(1, int(_gemini_cb_open_until_ts - time.time()))
        logger.debug("Gemini skip AI due to open circuit")
        with _LLM_METRICS_LOCK:
            _LLM_RUNTIME_METRICS["llm_fallback_total"] = int(_LLM_RUNTIME_METRICS.get("llm_fallback_total", 0)) + 1
        return None, meta

    text = _gemini_generate(prompt)
    if text:
        meta["ai_available"] = True
        return text, meta

    meta["ai_rate_limited"] = bool(time.time() < _gemini_cb_open_until_ts or _gemini_consecutive_429 > 0)
    meta["ai_error_code"] = "circuit_open" if time.time() < _gemini_cb_open_until_ts else ("rate_limited" if meta["ai_rate_limited"] else "generate_failed")
    eta = gemini_circuit_open_until_iso()
    if eta:
        meta["next_retry_at_iso"] = eta
    if meta["ai_rate_limited"]:
        meta["retry_in_s"] = max(1, int(_gemini_cb_open_until_ts - time.time())) if time.time() < _gemini_cb_open_until_ts else None
    with _LLM_METRICS_LOCK:
        _LLM_RUNTIME_METRICS["llm_fallback_total"] = int(_LLM_RUNTIME_METRICS.get("llm_fallback_total", 0)) + 1
    return None, meta


def gemini_generate_simple(prompt: str) -> str | None:
    """
    Một lượt prompt → text qua Gemini (dùng GEMINI_MODEL, GEMINI_FALLBACK_MODEL, circuit breaker).
    Dùng cho URL analyzer và các chỗ cần prompt tùy chỉnh — tránh gọi SDK trùng với model cứng.
    """
    return _gemini_generate(prompt)


def _gemini_generate(prompt: str) -> str | None:
    """Gọi Gemini với backoff, retry có giới hạn, circuit breaker — dùng nội bộ."""
    _ensure_gemini_client()
    if not _client:
        return None

    now = time.time()
    if now < _gemini_cb_open_until_ts:
        logger.debug("Gemini skip AI due to open circuit")
        return None

    primary = (os.getenv("GEMINI_MODEL", "gemini-2.0-flash") or "gemini-2.0-flash").strip()
    fallback = (os.getenv("GEMINI_FALLBACK_MODEL") or "").strip()
    models: list[str] = [primary]
    if fallback and fallback not in models:
        models.append(fallback)

    quota_backoff = bool(getattr(settings, "GEMINI_QUOTA_BACKOFF_SLEEP", False))
    max_retries = max(1, min(8, int(getattr(settings, "GEMINI_MAX_GENERATE_RETRIES", 4) or 4)))
    if not quota_backoff:
        max_retries = 1
    last_exc: BaseException | None = None
    saw_quota_failure = False

    for model in models:
        for attempt in range(max_retries):
            try:
                response = _client.models.generate_content(
                    model=model,
                    contents=prompt,
                )
                _gemini_record_success()
                return (response.text or "").strip() or None
            except Exception as e:
                last_exc = e
                if _is_gemini_quota_error(e):
                    saw_quota_failure = True
                    is_first_attempt = attempt == 0
                    is_last_attempt = attempt + 1 >= max_retries
                    if quota_backoff:
                        delay = _parse_retry_delay_seconds(e)
                        base = min(60.0, (2 ** attempt) * 0.85)
                        sleep_s = max(delay or 0.0, base)
                        sleep_s = min(90.0, max(0.4, sleep_s))
                        log_level = logging.WARNING if (is_first_attempt or is_last_attempt) else logging.DEBUG
                        logger.log(
                            log_level,
                            "Gemini quota/rate (model=%s attempt=%s/%s), sleep %.1fs — %s",
                            model,
                            attempt + 1,
                            max_retries,
                            sleep_s,
                            str(e)[:160],
                        )
                        time.sleep(sleep_s)
                        continue
                    logger.warning(
                        "Gemini 429 (model=%s) — bỏ sleep/retry dài (GEMINI_QUOTA_BACKOFF_SLEEP=false). %s",
                        model,
                        str(e)[:160],
                    )
                    break
                logger.warning("Gemini generation error (model=%s): %s", model, str(e)[:280])
                return None

    if saw_quota_failure and last_exc is not None and _is_gemini_quota_error(last_exc):
        _gemini_record_quota_failure()
        logger.warning(
            "Gemini hết quota sau retries. Chi tiết: %s",
            str(last_exc)[:220],
        )
    return None


def get_llm_runtime_metrics() -> dict[str, int]:
    with _LLM_METRICS_LOCK:
        return {
            "llm_quota_429_total": int(_LLM_RUNTIME_METRICS.get("llm_quota_429_total", 0)),
            "llm_fallback_total": int(_LLM_RUNTIME_METRICS.get("llm_fallback_total", 0)),
        }


def generate_ai_summary(title: str, content: str) -> str | None:
    if not _gemini_ready() or not content or len(content.strip()) < 50:
        return None
    low = content.lower()
    noise_terms = (
        "data:image/svg",
        "%3csvg",
        "radialgradient",
        "stop-color",
        "fill-opacity",
        "forgot password",
        "create new account",
        "đăng nhập",
        "đăng ký",
        "facebook lite",
    )
    if sum(1 for term in noise_terms if term in low) >= 2:
        return None

    prompt = (
        "Bạn là một AI chuyên phân tích tin tức và mạng xã hội. "
        "Hãy tóm tắt ngắn gọn phần NỘI DUNG CHÍNH sau đây trong 2-3 câu sao cho người đọc dễ hiểu ngay vấn đề cốt lõi. "
        "Viết bằng giọng văn chuyên nghiệp, báo chí, tự nhiên. "
        "Nếu dữ liệu chỉ là menu đăng nhập, navigation, mã SVG/data URI, URL tracking, hoặc không có phần thân bài rõ ràng, hãy trả đúng câu: "
        "\"Chưa đủ dữ liệu để tóm tắt nội dung chính.\" "
        "Không được suy đoán nội dung từ tiêu đề/preview khi thiếu phần thân bài. "
        "Bình luận, metadata và raw/debug text không được dùng để kết luận thay cho nội dung chính. "
        "Nội dung có thể còn tạp âm từ trang web (menu, quảng cáo, URL) — chỉ tóm tắt đúng chủ đề bài viết chính, bỏ qua quảng cáo và chuỗi kỹ thuật. "
        "KHÔNG trích URL, mã tracking, hay tên file ảnh. "
        "KHÔNG sử dụng các định dạng markdown như in đậm, in nghiêng hay gạch đầu dòng.\n\n"
        f"Tiêu đề bài viết: {title}\n"
        f"NỘI DUNG CHÍNH:\n{content[:4000]}"
    )

    text = _gemini_generate(prompt)
    if text:
        text = text.replace("- ", "").replace("* ", "")
    return text


def generate_trend_insight(comments_text: str) -> str | None:
    if not _gemini_ready() or not comments_text or len(comments_text.strip()) < 50:
        return None

    prompt = (
        "Bạn là một chuyên gia phân tích rủi ro truyền thông. "
        "Dưới đây là tập hợp các bình luận của người dùng về một bài viết/sự kiện. "
        "Hãy phân tích và đưa ra NHẬN ĐỊNH NGẮN GỌN (khoảng 3-4 câu) về: "
        "1. Sắc thái và thái độ chung của tập thể. "
        "2. Các vấn đề/điểm chú ý chính mà người dùng đang quan tâm hoặc tranh cãi. "
        "3. Có rủi ro truyền thông nào tiềm ẩn cần lưu ý. "
        "Viết một đoạn văn duy nhất, liền mạch, chuyên nghiệp, không gạch đầu dòng.\n\n"
        f"Bình luận:\n{comments_text[:6000]}"
    )

    return _gemini_generate(prompt)


_NEWS_ARTICLE_INSIGHT_CACHE: dict[int, tuple[float, dict[str, Any]]] = {}
_NEWS_INSIGHT_TTL_SEC = 3600


def _normalize_news_insight_dict(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    lines = raw.get("executive_lines")
    if not isinstance(lines, list):
        lines = []
    executive_lines = [str(x).strip() for x in lines if str(x).strip()][:8]

    kc = raw.get("key_claims")
    key_claims: list[dict[str, Any]] = []
    if isinstance(kc, list):
        for item in kc[:12]:
            if isinstance(item, str):
                key_claims.append({"text": item.strip()[:500], "needs_verification": True})
            elif isinstance(item, dict):
                t = (item.get("text") or item.get("claim") or "").strip()
                if t:
                    key_claims.append(
                        {
                            "text": t[:500],
                            "needs_verification": bool(item.get("needs_verification", True)),
                        }
                    )

    sh = raw.get("stakeholder_impact")
    stakeholder_impact: list[dict[str, Any]] = []
    if isinstance(sh, list):
        for item in sh[:8]:
            if not isinstance(item, dict):
                continue
            g = (item.get("group") or item.get("stakeholder") or "").strip()
            n = (item.get("note") or item.get("impact") or "").strip()
            if g or n:
                stakeholder_impact.append({"group": (g or "Nhóm liên quan")[:80], "note": (n or "")[:400]})

    ra = raw.get("recommended_actions_struct") or raw.get("actions_struct")
    rec_struct: list[dict[str, Any]] = []
    if isinstance(ra, list):
        for item in ra[:8]:
            if not isinstance(item, dict):
                continue
            t = (item.get("text") or item.get("action") or "").strip()
            if not t:
                continue
            pr = (item.get("priority") or "medium").strip().lower()
            if pr not in ("high", "medium", "low"):
                pr = "medium"
            dl = item.get("deadline_hint")
            rec_struct.append(
                {
                    "text": t[:500],
                    "priority": pr,
                    "deadline_hint": (str(dl).strip()[:80] if dl else None),
                }
            )

    sc = raw.get("suggested_comms")
    suggested_comms: list[dict[str, Any]] = []
    if isinstance(sc, list):
        for item in sc[:5]:
            if isinstance(item, str) and item.strip():
                suggested_comms.append({"tone": "PR", "text": item.strip()[:400]})
            elif isinstance(item, dict):
                tone = (item.get("tone") or "PR").strip()[:40]
                tx = (item.get("text") or "").strip()
                if tx:
                    suggested_comms.append({"tone": tone, "text": tx[:400]})

    cq = raw.get("customer_questions")
    customer_questions: list[str] = []
    if isinstance(cq, list):
        customer_questions = [str(x).strip() for x in cq if str(x).strip()][:8]

    aks = raw.get("alert_keyword_suggestions")
    alert_keywords: list[str] = []
    if isinstance(aks, list):
        alert_keywords = [str(x).strip() for x in aks if str(x).strip()][:8]

    nf = raw.get("narrative_framing")
    narrative = str(nf).strip()[:500] if nf else None
    re = raw.get("risk_explain")
    risk_explain = str(re).strip()[:500] if re else None
    csn = raw.get("compare_sources_note")
    compare_note = str(csn).strip()[:500] if csn else None
    ch = raw.get("clustering_hint")
    clustering = str(ch).strip()[:400] if ch else None

    if not executive_lines and not key_claims:
        return None

    return {
        "insufficient_data": bool(raw.get("insufficient_data", False)),
        "source": "llm",
        "executive_lines": executive_lines,
        "key_claims": key_claims,
        "stakeholder_impact": stakeholder_impact,
        "recommended_actions_struct": rec_struct,
        "suggested_comms": suggested_comms[:3],
        "customer_questions": customer_questions,
        "narrative_framing": narrative,
        "alert_keyword_suggestions": alert_keywords,
        "risk_explain": risk_explain,
        "compare_sources_note": compare_note,
        "clustering_hint": clustering,
    }


def _heuristic_news_article_insight_pack(
    *,
    title: str,
    body: str,
    sentiment: str,
    media_risk: dict[str, Any],
    key_points: list[str],
    implication: str,
    recommended_actions: list[str],
) -> dict[str, Any]:
    st = (sentiment or "neutral").lower()
    risk_level = (media_risk or {}).get("level") or "LOW"
    reasons = (media_risk or {}).get("reasons") or []
    risk_explain = f"Mức {risk_level}: " + (
        "; ".join(str(x) for x in reasons[:3]) if reasons else "Heuristic từ sentiment/comment/bài."
    )
    el: list[str] = []
    if title:
        el.append(f"Tiêu đề: {title[:200]}")
    if st == "negative":
        el.append("Bài đang gắn nhãn sentiment tiêu cực ở mức bài; nên ưu tiên đọc bình luận và bối cảnh thực tế trước khi phản hồi công khai.")
    elif st == "positive":
        el.append("Bài gắn sentiment tích cực; có thể tận dụng làm minh chứng tương tác/điểm sáng truyền thông nếu phù hợp chiến dịch.")
    else:
        el.append("Bài ở sắc thái trung lập; cần thêm tín hiệu từ bình luận/đồng chủ đề trước khi can thiệp mạnh.")

    for kp in (key_points or [])[:3]:
        if kp:
            el.append(f"Nội dung chính: {str(kp)[:240]}")

    kc: list[dict[str, Any]] = []
    for kp in (key_points or [])[:5]:
        t = str(kp or "").strip()
        if t:
            kc.append({"text": t[:400], "needs_verification": len(t) < 30})

    if not kc and title:
        kc = [{"text": f"Cần đọc bài gốc để xác nhận chi tiết: {title[:200]}", "needs_verification": True}]

    sh: list[dict[str, Any]] = []
    blob = f"{title}\n{body[:1200]}"
    low = blob.lower()
    if any(x in low for x in ("khách hàng", "người dùng", "dư luận", "cộng đồng")):
        sh.append({"group": "Người dùng / khách hàng", "note": "Có thể có tác động đến niềm tin/ý kiến công khai (suy luận từ từ khóa trong bài, chưa xác minh bên ngoài)."})
    if any(x in low for x in ("cơ quan", "bộ ", "chính phủ", "chính quyền", "nghị định", "luật ")):
        sh.append({"group": "Cơ quan quản lý / chính sách", "note": "Bài đề cập yếu tố quy định/điều hành; cân nhắc phối hợp pháp chế/compliance nội bộ nếu liên quan hoạt động doanh nghiệp."})
    if any(x in low for x in ("cổ đông", "nhà đầu tư", "tài chính", "cổ phiếu")):
        sh.append({"group": "Nhà đầu tư / tài chính", "note": "Có từ khoá liên quan thị trường/đầu tư; theo dõi kênh IR nếu chủ đề tác động danh mục."})
    if not sh:
        sh = [{"group": "Truyền thông công chúng", "note": "Mức tác động phụ thuộc mức lan tỏa; so khớp với khung tình huống khủng hoảng/đời sống thương hiệu của bạn."}]

    rec_struct: list[dict[str, Any]] = []
    for i, a in enumerate((recommended_actions or [])[:5]):
        rec_struct.append(
            {
                "text": str(a)[:500],
                "priority": "high" if i == 0 and st == "negative" else "medium",
                "deadline_hint": "Trong 24h" if st == "negative" and i < 2 else None,
            }
        )
    if not rec_struct and implication:
        rec_struct = [{"text": implication[:500], "priority": "medium", "deadline_hint": None}]

    comms = [
        {"tone": "Thận trọng / cập nhật", "text": "Chúng tôi đang rà soát thông tin và sẽ cập nhật tới công chúng khi có số liệu/hình ảnh thực địa đầy đủ."},
        {"tone": "Hợp tác với cơ quan/đối tác", "text": "Chúng tôi phối hợp theo khuôn khổ quy định, ưu tiên minh bạch, tránh trả lời sớm khi chưa xác minh nội bộ."},
        {"tone": "Cộng đồng", "text": "Chúng tôi cảm ơn sự quan tâm và sẵn sàng cung cấp thông tin tại các kênh truyền thông chính thức, tránh hứa hẹn ngoài phạm vi kiểm chứng."},
    ]

    return {
        "insufficient_data": len((body or "").strip()) < 50,
        "source": "heuristic",
        "executive_lines": el[:8],
        "key_claims": kc,
        "stakeholder_impact": sh,
        "recommended_actions_struct": rec_struct,
        "suggested_comms": comms,
        "customer_questions": [],
        "narrative_framing": "Heuristic: giọng điệu trọng tâm chưa phân tích bằng mô hình; hãy đọc bài gốc khi cần phân tích sâu.",
        "alert_keyword_suggestions": [w for w in (title or "").split() if len(w) > 3][:3],
        "risk_explain": risk_explain[:500],
        "compare_sources_note": None,
        "clustering_hint": "Tính năng gom cụm theo sự kiện đang mở rộng; hãy dùng cùng chủ đề/từ khoá trong 24–48h để so bài tương tự.",
    }


def generate_news_article_insight_pack(
    *,
    article_id: int,
    title: str,
    body: str,
    sentiment: str,
    media_risk: dict[str, Any],
    key_points: list[str],
    implication: str,
    recommended_actions: list[str],
    related_sources: list[str],
    comments_for_prompt: list[str],
) -> dict[str, Any]:
    """
    Gói insight cho PR/comms: JSON có cấu trúc, cache theo article_id, fallback an toàn.
    """
    now = time.time()
    hit = _NEWS_ARTICLE_INSIGHT_CACHE.get(article_id)
    if hit and now - hit[0] < _NEWS_INSIGHT_TTL_SEC:
        pack = dict(hit[1])
        meta = pack.get("ai_meta") if isinstance(pack.get("ai_meta"), dict) else {}
        meta = {**meta, "from_cache": True, "ai_available": bool(meta.get("ai_available", pack.get("source") == "llm"))}
        pack["ai_meta"] = meta
        return pack

    heuristic = _heuristic_news_article_insight_pack(
        title=title,
        body=body,
        sentiment=sentiment,
        media_risk=media_risk,
        key_points=key_points,
        implication=implication,
        recommended_actions=recommended_actions,
    )

    text_blob = (body or "").strip()
    if not _gemini_ready() or len(text_blob) < 50:
        pack = dict(heuristic)
        pack["ai_meta"] = {"ai_available": False, "from_cache": False, "reason": "no_llm_or_short_body"}
        _NEWS_ARTICLE_INSIGHT_CACHE[article_id] = (now, pack)
        return pack

    comm_lines = "\n".join(f"- {c[:400]}" for c in (comments_for_prompt or [])[:25])
    if len(comm_lines) < 20:
        comm_lines = "(Chưa đủ bình luận công khai rút gọn — không dùng để bịa trích dẫn.)"

    related_src = ", ".join(related_sources[:6]) or "(một nguồn)"

    prompt = (
        "Bạn là cố vấn truyền thông (PR/Communications) bản địa tiếng Việt. "
        "Chỉ dựa trên tiêu đề + nội dung bài + tóm tắt tín hiệu rủi ro/comment bên dưới. "
        "TUYỆT ĐỐI không bịa tên, số liệu, trích dẫn, hay sự kiện không xuất hiện rõ ràng trong văn bản. "
        "Nếu nội dung quá mỏng, hoặc chủ yếu là giao diện web/đăng nhập, đặt insufficient_data=true. "
        "Nếu không thể tách dòng ý/claim chắc chắn, dùng key_claims ngắn với needs_verification=true. "
        "stakeholder_impact chỉ suy luận từ chủ đề/đối tượng được bài nhắc; không suy rộng ra ngoài. "
        "Trả về DUY NHẤT JSON hợp lệ (không markdown).\n"
        "Schema bắt buộc:\n"
        "{\n"
        '  "insufficient_data": true|false,\n'
        '  "executive_lines": ["5-8 dòng, mỗi dòng 1 câu ngắn"],\n'
        '  "key_claims": [\n'
        '    {"text": "một mệnh đề/ý có thể kiểm", "needs_verification": true|false}\n'
        "  ],\n"
        '  "stakeholder_impact": [\n'
        '    {"group": "Nhóm (vd: KH, đối tác, CĐ, cơ quan, truyền thông, người lao động...)",\n'
        '     "note": "1 câu tác động, căn theo bài"}\n'
        "  ],\n"
        '  "recommended_actions_struct": [\n'
        '     {"text": "...", "priority": "high|medium|low", "deadline_hint": "gợi ý 24-72h|tuần|..." hoặc null}\n'
        "  ],\n"
        '  "suggested_comms": [\n'
        '     {"tone": "Cập nhật/Trấn an/Hợp tác" , "text": "1-2 câu"}\n'
        "  ],\n"
        '  "customer_questions": ["Câu hỏi/khúc mắc tiềm tàng người đọc (nếu bài gợi) — tối đa 4"],\n'
        '  "narrative_framing": "Phê phán|trung lập|tích cực|hỗn hợp (ngắn) hoặc null nếu không rõ",\n'
        '  "alert_keyword_suggestions": ["2-4 từ khoá giám sát" ],\n'
        '  "risk_explain": "1-2 câu vì mức rủi ro/ưu tiên, liên hệ tín hiệu trong bài/comment nếu có",\n'
        '  "compare_sources_note": "Nếu nhiều nguồn liên quan, 1 câu so sánh hướng tường thuật; else null",\n'
        '  "clustering_hint": "Gợi ý gom tin theo vụ sự kiện (1 câu) nếu có; else null"\n'
        "}\n"
        f"Sentiment bài: {sentiment}, Mức rủi ro hệ thống: {media_risk.get('level')}, "
        f"Score: {media_risk.get('score')}, Lý do: {json.dumps((media_risk or {}).get('reasons', [])[:4], ensure_ascii=False)}\n"
        f"Nguồn liên quan (cùng chủ đề): {related_src}\n"
        f"Tiêu đề: {title[:500]}\n"
        f"Nội dung chính (rút gọn):\n{text_blob[:5000]}\n\n"
        f"Comment (rút gọn, không cần trích danh tính):\n{comm_lines}\n"
    )

    raw_text = _gemini_generate(prompt)
    pack_out: dict[str, Any] | None = None
    if raw_text:
        t = raw_text.strip()
        if t.startswith("```"):
            t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
            t = re.sub(r"\s*```\s*$", "", t)
        try:
            obj = json.loads(t)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict):
            pack_out = _normalize_news_insight_dict(obj)

    if not pack_out:
        pack = dict(heuristic)
        pack["source"] = "heuristic"
        pack["ai_meta"] = {"ai_available": False, "from_cache": False, "reason": "llm_unavailable_or_parse"}
    else:
        h = heuristic
        pack = {
            "insufficient_data": bool(pack_out.get("insufficient_data", False)),
            "source": "llm",
            "executive_lines": pack_out.get("executive_lines") or h.get("executive_lines", []),
            "key_claims": pack_out.get("key_claims") or h.get("key_claims", []),
            "stakeholder_impact": pack_out.get("stakeholder_impact") or h.get("stakeholder_impact", []),
            "recommended_actions_struct": pack_out.get("recommended_actions_struct")
            or h.get("recommended_actions_struct", []),
            "suggested_comms": (pack_out.get("suggested_comms") or [])[:3] or h.get("suggested_comms", []),
            "customer_questions": pack_out.get("customer_questions") or h.get("customer_questions", []),
            "narrative_framing": pack_out.get("narrative_framing") or h.get("narrative_framing"),
            "alert_keyword_suggestions": pack_out.get("alert_keyword_suggestions") or h.get("alert_keyword_suggestions", []),
            "risk_explain": pack_out.get("risk_explain") or h.get("risk_explain"),
            "compare_sources_note": pack_out.get("compare_sources_note") or h.get("compare_sources_note"),
            "clustering_hint": pack_out.get("clustering_hint") or h.get("clustering_hint"),
        }
        if pack["insufficient_data"] and not pack.get("executive_lines"):
            pack["executive_lines"] = h.get("executive_lines", [])
        pack["ai_meta"] = {"ai_available": bool(raw_text and pack_out), "from_cache": False, "reason": "llm" if pack_out else "heuristic"}

    _NEWS_ARTICLE_INSIGHT_CACHE[article_id] = (now, pack)
    return pack


def generate_rag_answer_grounded(
    question: str,
    context_blocks: list[dict],
    *,
    allow_general_knowledge: bool = False,
    detail_level: str = "normal",
    conversation_context: str = "",
) -> tuple[str | None, dict[str, Any]]:
    """
    RAG với trích dẫn bắt buộc [1]..[n], TL;DR + Chi tiết + Giới hạn.
    Dùng gemini_generate_with_meta (không sleep dài) — trả (text, meta) để API báo fallback/429.
    """
    meta: dict[str, Any] = {
        "ai_available": False,
        "ai_error_code": None,
        "ai_rate_limited": False,
        "next_retry_at_iso": None,
        "answer_mode": "internal",
    }
    q = (question or "").strip()
    if not q:
        return None, {**meta, "ai_error_code": "empty_question"}

    if not context_blocks:
        if not allow_general_knowledge:
            return None, {**meta, "ai_error_code": "no_corpus"}
        prompt_gk = (
            "Bạn là trợ lý Reputa. Người dùng BẬT 'kiến thức chung' và **không** có dữ liệu nội bộ kèm theo.\n"
            "Trả lời ngắn, trung lập, rõ ràng. BẮT ĐẦU bằng dòng: [KIẾN THỨC CHUNG — KHÔNG TỪ DỮ LIỆU REPUTA].\n"
            "Không bịa số liệu, không giả dạng dữ liệu từ khách hàng. Nếu không chắc, nói không chắc.\n"
            f"Câu hỏi: {q}\n"
        )
        text, gmeta = gemini_generate_with_meta(prompt_gk)
        meta.update({k: gmeta.get(k) for k in ("ai_error_code", "ai_rate_limited", "next_retry_at_iso") if gmeta.get(k) is not None})
        if text and text.strip():
            meta["ai_available"] = True
            meta["answer_mode"] = "general"
            return text.strip(), meta
        return None, meta

    context_lines: list[str] = []
    for idx, item in enumerate(context_blocks[:8], start=1):
        title = (item.get("title") or "Nguồn đã crawl").strip()
        source = (item.get("source") or item.get("type") or "nội bộ").strip()
        st = item.get("created_at")
        if st is not None and hasattr(st, "isoformat"):
            st_s = st.isoformat()[:19] + "Z"
        else:
            st_s = str(st) if st else "—"
        url = (item.get("source_url") or "—")[:500]
        snippet = (item.get("snippet") or "").strip()
        if not snippet:
            continue
        context_lines.append(
            f"[{idx}] (loại: {item.get('type', '—')}) Tiêu đề: {title}\n"
            f"     Nguồn/đăng: {source} | Thời gian: {st_s}\n"
            f"     Link: {url}\n"
            f"     Trích: {snippet[:1200]}"
        )

    if not context_lines:
        return None, {**meta, "ai_error_code": "no_snippets"}

    max_words = 110 if (detail_level or "") == "compact" else (320 if (detail_level or "") == "detailed" else 200)
    extra_conv = ""
    cc = (conversation_context or "").strip()
    if cc:
        extra_conv = f"\nBối cảnh hội thoại gần đây (chỉ để hiểu intent, KHÔNG coi là bằng chứng):\n{cc[:900]}\n"

    gk_line = (
        "Phần **[KIẾN THỨC CHUNG]** (tùy chọn, tối đa 2 câu) chỉ để giải thích thuật ngữ — đặt sau mục Giới hạn, KHÔNG được mâu thuẫn [1]..[n], KHÔNG thêm số liệu không có trong trích.\n"
        if allow_general_knowledge
        else "CẤM mọi kiến thức ngoài các mục [1]..[n]. CẤM khẳng định số liệu, %, tên tổ chức, thời điểm nếu không lấy trực tiếp từ trích [1]..[n] (truy xuất nội bộ chỉ theo từ khóa, không đoán bổ sung). Nếu không thấy trong trích, ghi: không đủ dữ liệu nội bộ.\n"
    )

    prompt = (
        "Bạn là Trợ lý Reputa — trả lời bằng tiếng Việt, chuyên nghiệp, trung lập, phục vụ PR/communications.\n"
        "Chỉ dựa trên bằng chứng từ các mục [1], [2], ... dưới đây. "
        f"{gk_line}\n"
        f"{extra_conv}\n"
        "ĐỊNH DẠNG BẮT BUỘC (Markdown, đúng thứ tự):\n"
        "**Kết luận nhanh (2-4 dòng):**\n"
        "(Ngắn gọn, đi thẳng vào kết luận, có [k] nếu là nhận định quan trọng.)\n\n"
        "**Vì sao:**\n"
        "- 3 bullet, mỗi bullet phải có [k].\n\n"
        "**Nên làm gì tiếp (ưu tiên):**\n"
        "- 3-5 bullet hành động thực tế, ưu tiên cao -> thấp.\n\n"
        "**Bằng chứng dữ liệu:**\n"
        "- Liệt kê nguồn chính theo [k], kèm thời gian/ngữ cảnh ngắn.\n\n"
        "**Mức tin cậy:**\n"
        "- cao|vừa|thấp + lý do ngắn.\n\n"
        "**Giới hạn:**\n(1-2 câu: dữ liệu có thể chưa đủ/không nhất quán.)\n"
        f"Tổng tối đa khoảng {max_words} từ.\n\n"
        f"Câu hỏi: {q}\n\n"
        "BẰNG CHỨNG NỘI BỘ:\n"
        + "\n\n".join(context_lines)
        + "\n\nNếu bằng chứng KHÔNG trả lời được câu hỏi, trong **TL;DR** phải ghi rõ: 'Trong hệ thống Reputa hiện không có dữ liệu đủ để kết luận' "
        "và gợi ý 1 hành động (ví dụ: mở rộng ngày, thêm từ khóa, chạy crawl, bật monitor nguồn).\n"
    )

    text, gmeta = gemini_generate_with_meta(prompt)
    for k in ("ai_error_code", "ai_rate_limited", "next_retry_at_iso"):
        if gmeta.get(k) is not None:
            meta[k] = gmeta.get(k)
    if text and text.strip():
        meta["ai_available"] = True
        out = text.strip()
        words = out.split()
        if len(words) > max(120, int(max_words * 1.35) + 40):
            out = " ".join(words[: int(max_words * 1.25)]).rstrip(" ,;") + "…"
        return out, meta
    return None, meta


def generate_rag_answer(question: str, context_blocks: list[dict]) -> str | None:
    """Tương thích ngược — chỉ trả nội dung hoặc None."""
    t, _ = generate_rag_answer_grounded(
        question,
        context_blocks,
        allow_general_knowledge=False,
        detail_level="normal",
        conversation_context="",
    )
    return t


def generate_structured_url_analysis(
    *,
    platform: str,
    title: str,
    main_content: str,
    metrics: dict[str, Any],
    comments: list[dict[str, Any]],
    data_quality_tier: str,
) -> dict[str, Any] | None:
    """
    Phân tích có cấu trúc — chỉ nhận text đã làm sạch + mẫu BL + metrics; không nhận HTML.
    Trả dict để merge vào ai_analysis hoặc None khi không gọi được LLM / dữ liệu quá nghèo.
    """
    if not _gemini_ready():
        return None
    body = (main_content or "").strip()
    if len(body) < 50:
        return None
    if data_quality_tier == "poor":
        return None

    comment_lines: list[str] = []
    for c in comments[:40]:
        a = (c.get("author_name") or c.get("username") or "?").strip()
        t = (c.get("text") or c.get("comment_text") or "").strip()
        if len(t) < 2:
            continue
        comment_lines.append(f"- {a}: {t[:320]}")
    comments_blob = "\n".join(comment_lines) if comment_lines else "(Không có bình luận trích xuất.)"

    met = {k: metrics.get(k) for k in ("likes", "comments", "shares", "views", "saves") if metrics.get(k) is not None}

    prompt = (
        "Bạn là chuyên gia truyền thông. Trả về DUY NHẤT một JSON hợp lệ (không markdown, không giải thích ngoài JSON).\n"
        "Schema bắt buộc:\n"
        '{\n'
        '  "summary": "3-6 câu tiếng Việt, đúng trọng tâm nội dung chính; không lan man; không suy đoán vượt quá dữ liệu",\n'
        '  "key_points": ["bullet 1", "bullet 2", ... tối đa 7],\n'
        '  "sentiment_main": "positive|neutral|negative",\n'
        '  "sentiment_comments_overview": "một câu về khí chất bình luận nếu có; nếu không có BL thì nói rõ",\n'
        '  "risk_note": "1-2 câu rủi ro truyền thông hoặc \'chưa đủ dữ liệu\'",\n'
        '  "suggested_actions": ["hành động 1", "hành động 2", "tối đa 5"]\n'
        "}\n"
        "Quy tắc: không bịa sự kiện; nếu chỉ có preview/thiếu thân bài thì summary phải nói 'chưa đủ phần thân bài'.\n"
        "Nền tảng: " + str(platform) + "\n"
        "Chất lượng dữ liệu (tier): " + str(data_quality_tier) + "\n"
        f"Tiêu đề: {title[:400]}\n"
        f"Metrics (ước lượng từ crawl): {json.dumps(met, ensure_ascii=False)}\n"
        f"NỘI DUNG CHÍNH (đã làm sạch):\n{body[:4200]}\n\n"
        f"Mẫu bình luận (đã rút gọn):\n{comments_blob[:6500]}\n"
    )

    raw = _gemini_generate(prompt)
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```\s*$", "", text)
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("structured url analysis: JSON parse failed")
        return None
    if not isinstance(out, dict):
        return None
    summary = (out.get("summary") or "").strip()
    if not summary or "json" in summary.lower()[:40]:
        return None
    kps = out.get("key_points")
    if not isinstance(kps, list):
        kps = []
    kps = [str(x).strip() for x in kps if str(x).strip()][:7]
    return {
        "summary": summary[:2500],
        "key_points": kps,
        "sentiment_main_llm": (out.get("sentiment_main") or "neutral").strip(),
        "sentiment_comments_overview": (out.get("sentiment_comments_overview") or "").strip()[:500],
        "risk_note_llm": (out.get("risk_note") or "").strip()[:600],
        "suggested_actions_llm": [str(x).strip() for x in (out.get("suggested_actions") or []) if str(x).strip()][:5],
    }


def generate_page_monitor_insights_pack(
    *,
    page_name: str,
    page_url: str,
    page_type: str,
    posts: list[dict[str, Any]],
    stats_line: str,
) -> dict[str, Any]:
    """
    Gói AI cho Social Monitor — không chặn crawl; gọi sau khi đã có dữ liệu.
    Trả dict có insufficient_data khi thiếu Gemini hoặc text quá ngắn.
    """
    blob_posts: list[str] = []
    for p in posts[:12]:
        pid = p.get("id")
        txt = (p.get("content_text") or "").strip()
        if len(txt) < 15:
            txt = (p.get("post_url") or "").strip()
        blob_posts.append(
            f"- post_id={pid} sentiment={p.get('sentiment')} risk={p.get('risk_score')} comments={p.get('total_comments')} text={txt[:520]}"
        )
    combined = "\n".join(blob_posts)
    if not _gemini_ready() or len(combined.strip()) < 40:
        return _page_monitor_ai_fallback("Không có Gemini hoặc chưa đủ nội dung bài để phân tích.")

    prompt = (
        "Bạn là AI trợ lý truyền thông/chăm sóc uy tín (Social CRM). "
        "Chỉ dựa trên dữ liệu đã crawl sau — KHÔNG bịa sự kiện; nếu không đủ text thì đặt insufficient_data=true.\n"
        "Trả về DUY NHẤT một JSON hợp lệ (không markdown).\n"
        "Schema:\n"
        '{\n'
        '  "insufficient_data": false,\n'
        '  "trust_brief": {\n'
        '    "lines": ["dòng 1 tiếng Việt","dòng 2","tối đa 5 dòng ngắn"],\n'
        '    "sentiment_overview": "một câu",\n'
        '    "risk_hint": "một câu"\n'
        "  },\n"
        '  "why_posts": [\n'
        '    {"post_id": 123, "bullets": ["ưu điểm/rủi ro","đối tượng ảnh hưởng","mức độ khẩn"]}\n'
        "  ],\n"
        '  "risk_panel": {\n'
        '    "score": 0,\n'
        '    "reasons": ["tối đa 4"],\n'
        '    "trigger_words": ["tối đa 8 từ/khối rút từ dữ liệu thật"]\n'
        "  },\n"
        '  "comment_intel": "một đoạn: chủ đề BL, ủng hộ/ phản đối, câu hỏi lặp — hoặc nói không đủ BL",\n'
        '  "suggested_actions": ["tối đa 5 hành động ưu tiên"],\n'
        '  "reply_assistant": {\n'
        '    "draft_pr": "bản nháp ngắn giọng PR",\n'
        '    "draft_support": "bản nháp CSKH",\n'
        '    "caution": "khi không nên phản hồi công khai"\n'
        "  },\n"
        '  "narrative_framing": "nếu có keyword/thương hiệu trong dữ liệu thì mô tả narrative đang thấy; nếu không có thì null"\n'
        "}\n"
        f"Tên nguồn: {page_name}\nURL: {page_url}\nLoại: {page_type}\n"
        f"Thống kê nhanh: {stats_line}\n\n"
        f"Bài viết (đã rút gọn):\n{combined[:12000]}\n"
    )

    raw = _gemini_generate(prompt)
    if not raw:
        return _page_monitor_ai_fallback("Gemini không phản hồi.")
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```\s*$", "", text)
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("page_monitor_ai: JSON parse failed")
        return _page_monitor_ai_fallback("Không parse được JSON từ LLM.")
    if not isinstance(out, dict):
        return _page_monitor_ai_fallback("LLM trả không phải object.")
    out.setdefault("insufficient_data", False)
    return out


def _page_monitor_ai_fallback(reason: str) -> dict[str, Any]:
    return {
        "insufficient_data": True,
        "reason": reason,
        "trust_brief": {"lines": [], "sentiment_overview": "", "risk_hint": ""},
        "why_posts": [],
        "risk_panel": {"score": None, "reasons": [], "trigger_words": []},
        "comment_intel": "",
        "suggested_actions": [],
        "reply_assistant": {"draft_pr": "", "draft_support": "", "caution": ""},
        "narrative_framing": None,
    }


def generate_reply_draft(context: str, tone: str = "professional") -> str | None:
    """Generate a concise suggested reply. Returns None when Gemini is unavailable."""
    if not _gemini_ready() or not context or len(context.strip()) < 10:
        return None
    prompt = (
        "Bạn là chuyên viên PR/CSKH. Soạn một phản hồi tiếng Việt ngắn, lịch sự, không hứa quá mức, không nhận lỗi pháp lý khi chưa xác minh.\n"
        "Yêu cầu:\n"
        "- 2-4 câu.\n"
        "- Giọng điệu: " + tone + ".\n"
        "- Không tự đăng, chỉ là bản nháp.\n"
        "- Nếu nội dung có dấu hiệu khủng hoảng nghiêm trọng, nhắc cần xác minh nội bộ trước.\n\n"
        f"Nội dung cần phản hồi:\n{context[:2500]}\n\n"
        "Bản nháp:"
    )
    text = _gemini_generate(prompt)
    if not text:
        return None
    return " ".join(text.split()[:120])
