"""
RAG Chat — truy xuất lexical (không embedding).
Điểm số heuristic, có thể log/serialize để debug; không tự nhận là semantic search.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Any, TypeVar

# --- Chữ thường, bỏ dấu, đồng bộ với truy vấn (cũ: _fold) ---

def fold(text: str) -> str:
    value = unicodedata.normalize("NFKD", text or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value.lower().replace("đ", "d")


# Stopwords mở rộng (đã gập chữ); giữ tập gọn, tránh “ăn mất” từ cần tìm
VI_STOP: frozenset[str] = frozenset(
    {
        "toi", "tôi", "cho", "can", "cần", "hay", "biet", "biết", "la", "là",
        "nhung", "những", "cac", "các", "ve", "về", "hien", "hiện", "tai", "tại",
        "nao", "nào", "gi", "gì", "co", "có", "khong", "không", "trong", "cua", "của",
        "cung", "cũng", "cang", "cả", "dang", "đang", "da", "đã", "se", "sẽ", "vua",
        "mới", "khi", "thi", "thì", "ma", "mà", "nhu", "như", "theo", "tu", "từ", "o",
        "o",  # lọc 1 chữ lẻ; regex đã cần len>=3
        "mot", "một", "hai", "ba", "bon", "bốn", "nam", "làm", "cai", "cái", "giai",
    }
)

# Từ đồng nghĩa/variant nhỏ (chỉ key gập chữ) → thêm từ khi tạo term (không “phình” quá 12 term)
# Giá trị: tuple các biến thể đã fold
VI_SYNONYM_EXTRA: dict[str, tuple[str, ...]] = {
    "lai suat": ("lãi", "lai", "lãi suất", "lãi suat"),
    "lãi suất": ("lai suat", "lai"),
    "ty le": ("tỷ lệ", "tile", "ti le", "tỷ lệ "),
    "bình luận": ("binh luan", "bl", "comment"),
    "bình luan": ("bình luận", "binh luan"),
    "khung hoang": ("khủng hoang", "khủng hoảng", "crisis"),
    "truyen thong": ("truyền thông", "truyentong"),
    "tiet cuc": ("tiêu cực", "tieu cuc", "neg"),
    "dương tính": ("duong tinh", "positive"),  # PR ngữ cảnh tối thiểu
}

# BM25 (Okapi) — không cần toàn bộ index; ước lượng idf theo độ dài từ
K1, B, AVG_DL = 1.15, 0.72, 400.0


def _idf_synthetic(term: str) -> float:
    """Ước tính sử dụng độ dài: từ càng dài, thỉnh thoảng càng hữu hạn."""
    n = max(1, min(len(term), 18))
    return 0.55 + 0.2 * (n - 1) * 0.1


def _term_tf(folded_doc: str, term: str) -> int:
    if not term or len(term) < 2:
        return 0
    c = 0
    i = 0
    while True:
        j = folded_doc.find(term, i)
        if j < 0:
            break
        c += 1
        i = j + max(1, len(term) // 2)  # tránh đếm chồng quá sát
    return c


def bm25_like_sum(folded_doc: str, terms: list[str], doc_len: int) -> tuple[float, dict[str, int]]:
    tfmap: dict[str, int] = {t: _term_tf(folded_doc, t) for t in terms}
    dl = max(40, min(doc_len, 5000))
    s = 0.0
    for t in terms:
        tf = float(tfmap.get(t, 0) or 0.0)
        if tf < 0.1:
            continue
        idf = _idf_synthetic(t)
        denom = tf + K1 * (1.0 - B + B * (float(dl) / AVG_DL))
        s += idf * (tf * (K1 + 1.0)) / max(denom, 1e-6)
    return s, tfmap


def hit_ratio(terms: list[str], tfmap: dict[str, int]) -> float:
    if not terms:
        return 0.0
    n = sum(1 for t in terms if tfmap.get(t, 0) > 0)
    return n / len(terms)


def phrase_contiguity_bonus(folded: str, terms: list[str]) -> float:
    b = 0.0
    for i in range(len(terms) - 1):
        if f"{terms[i]} {terms[i+1]}" in folded:
            b += 0.4
    return min(1.2, b)


def fuzzy_substring_hits(folded_doc: str, terms: list[str]) -> int:
    """Bổ sung: khớp một phần 4+ ký tự khi từ chính 0 match (cũ)."""
    h = 0
    for term in terms:
        if not term or len(term) < 2:
            continue
        if term in folded_doc and _term_tf(folded_doc, term) > 0:
            continue
        for part in re.findall(r"[a-z0-9]{4,18}", term):
            if part in folded_doc and len(part) >= 4:
                h += 1
                break
    return h


def query_terms(raw_query: str) -> list[str]:
    s = re.sub(r"\s+", " ", (raw_query or "").strip())
    f = fold(s)
    toks: list[str] = []
    for token in re.findall(r"[a-z0-9]+", f):
        if len(token) < 3 or token in VI_STOP:
            continue
        if token not in toks:
            toks.append(token)
        if len(toks) >= 20:
            break
    # Đồng nghĩa theo câu
    fflat = f.replace(" ", "")
    for key, alts in VI_SYNONYM_EXTRA.items():
        fk = fold(key)
        if fk.replace(" ", "") in fflat or (len(fk) > 5 and fk in f):
            for a in alts:
                fa = fold(a)
                w = re.findall(r"[a-z0-9]+", fa)
                for t in w:
                    if len(t) >= 3 and t not in toks and t not in VI_STOP and len(toks) < 22:
                        toks.append(t)
    return toks[:20]


# --- Cổng “ý định” tối thiểu: tránh khớp chỉ vì từ dùng nhiều (vd: “ngân hàng” trong bài quảng cáo) ---

def _spaced(f: str) -> str:
    if not f or not f.strip():
        return ""
    s = f.strip()
    if not s.startswith(" "):
        s = " " + s
    if not s.endswith(" "):
        s = s + " "
    return s


def interest_rate_query_intent(folded_q: str) -> bool:
    """
    Câu hỏi rõ về lãi suất (có từ lai+suat hoặc bigram tương đương).
    """
    f = (folded_q or "").lower()
    if re.search(r"lai\s*suat|lai\s*chi\s*chinh|bieu\s*lai", f):
        return True
    sf = _spaced(f)
    if " lai " in sf and " suat " in sf:
        return True
    if "lai" in f and "suat" in f and ("ngan" in f or "hang" in f):
        return True
    return False


def document_mentions_interest_rate(folded_doc: str) -> bool:
    f = folded_doc or ""
    if re.search(
        r"lai\s*suat|lai[\s,./\-]+suat|lai\s+vay|bieu\s*lai|ty\s*suat|ti\s*suat|ty\s*le",
        f,
    ):
        return True
    sf = _spaced(f)
    if " lai " in sf and " suat " in sf:
        return True
    if re.search(r"\d+[\d.,]*\s*%\s*(/nam|/năm)?", f) and ("lai" in f or "suat" in f):
        return True
    return False


def passes_lexical_intent_gates(folded_q: str, text_for_scoring: str) -> bool:
    """
    Lọc bỏ tài liệu không còn cùng chủ đề tối thiểu với câu hỏi (heuristic, không cần embedding).
    `folded_q` nên là kết quả _fold() của câu hỏi.
    """
    fdoc = fold(text_for_scoring)
    if interest_rate_query_intent(folded_q or ""):
        return document_mentions_interest_rate(fdoc)
    return True


def filter_score_margin(
    items: list[Any],
    *,
    top_ratio: float = 0.62,
    min_abs: float = 0.1,
) -> list[Any]:
    """
    Bỏ các bản ghi quá thấp so với bản tốt nhất (tránh kéo 0.2–0.3 cùng khớp từ chung).
    """
    if not items:
        return items
    top = float(getattr(items[0], "score", 0) or 0)
    if top <= 0.01:
        return items
    cut = max(min_abs, top * top_ratio)
    return [e for e in items if (getattr(e, "score", 0) or 0) >= cut]


def score_text_lexical(
    text: str,
    terms: list[str],
) -> tuple[float, dict[str, Any]]:
    """
    Trả về (điểm 0~1) và object chi tiết (debug).
    Công thức: BM25 tổng hợp (chuẩn hóa) + hit ratio + frase + mờ nhẹ.
    """
    if not text or not terms:
        return 0.0, {"reason": "no_text_or_terms"}

    folded = fold(text)
    dl = len(folded)
    bm, tfmap = bm25_like_sum(folded, terms, dl)
    # Chuẩn hóa BM25 batch đơn giến (cùng scale ứng dụng)
    bm25_norm = 1.0 - math.exp(-min(2.2, bm / max(0.6, 0.35 * len(terms) + 0.1)))
    hr = hit_ratio(terms, tfmap)
    ph = phrase_contiguity_bonus(folded, terms) / 1.2
    if hr == 0.0 and bm < 0.2:
        fz = min(0.15, 0.04 * float(fuzzy_substring_hits(folded, terms)))
    else:
        fz = 0.0

    score_01 = min(
        1.0,
        0.46 * bm25_norm + 0.34 * hr + 0.12 * ph + 0.08 * min(1.0, bm / 4.0) + fz,
    )
    detail: dict[str, Any] = {
        "bm25_sum": round(bm, 4),
        "bm25_norm": round(bm25_norm, 4),
        "hit_ratio": round(hr, 4),
        "phrase_bonus": round(ph, 4),
        "fuzzy": round(fz, 4),
        "term_tf": {k: tfmap[k] for k in terms if tfmap.get(k, 0) > 0},
    }
    return float(round(score_01, 4)), detail


# --- Snippet tương tự rag_chat ---

def best_snippet(text: str, terms: list[str], max_len: int = 360) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= max_len:
        return clean
    folded = fold(clean)
    pos = -1
    for term in terms:
        if term in folded:
            pos = folded.find(term)
        if pos >= 0:
            break
    if pos < 0:
        return clean[:max_len].rstrip() + "..."
    start = max(0, pos - max_len // 3)
    return ("..." if start else "") + clean[start : start + max_len].rstrip() + "..."


T = TypeVar("T", bound=Any)


def _url_key(u: str | None) -> str:
    if not u or (u or "").strip() in ("#", "—", "-"):
        return ""
    s = (u or "").split("?")[0].split("#")[0].strip().lower()
    s = s.rstrip("/")
    if not s or s in ("#", "/"):
        return ""
    return s[:512]


def dedupe_by_url(
    items: list[T],
) -> tuple[list[T], int]:
    """Cùng URL: giữ bản ghi điểm cao hơn (cả relative path internal /monitor/...)."""
    if not items:
        return [], 0
    best: dict[str, T] = {}
    for it in items:
        u = str(getattr(it, "source_url", None) or "")
        t = str(getattr(it, "type", ""))
        tit = str(getattr(it, "title", ""))[:120]
        sn = str(getattr(it, "snippet", ""))[:40]
        k = _url_key(u) or f"nf|{t}|{tit}|{sn}"
        cur = best.get(k)
        if cur is None or (getattr(cur, "score", 0) or 0) < (getattr(it, "score", 0) or 0):
            best[k] = it
    n_drop = max(0, len(items) - len(best))
    return sorted(best.values(), key=lambda x: getattr(x, "score", 0), reverse=True), n_drop


def _evidence_seen_key(ev: T) -> str:
    u = _url_key(str(getattr(ev, "source_url", None) or ""))
    if u:
        return f"url:{u}"
    return f"{getattr(ev, 'type', '')}|{str(getattr(ev, 'title', ''))[:80]}|{str(getattr(ev, 'snippet', ''))[:40]}"


def diversify_evidences(
    evidences: list[T],
    limit: int,
) -> list[T]:
    """Xoay vòng theo loại; trùng URL (cùng nguồn) bỏ qua ở lượt này."""
    if not evidences:
        return []
    order = ["article", "comment", "social_post", "social_comment"]
    buckets: dict[str, list[T]] = defaultdict(list)
    for ev in evidences:
        buckets[str(getattr(ev, "type", "article") or "article")].append(ev)
    for k2 in list(buckets.keys()):
        buckets[k2].sort(key=lambda x: getattr(x, "score", 0), reverse=True)
    result: list[T] = []
    seen: set[str] = set()
    for _ in range(limit * 3):
        if len(result) >= limit:
            break
        added = False
        for t in order:
            while buckets.get(t) and len(result) < limit:
                ev = buckets[t].pop(0)
                k = _evidence_seen_key(ev)
                if k in seen:
                    continue
                seen.add(k)
                result.append(ev)
                added = True
                break
        if not added:
            rem = [e for t2 in order for e in (buckets.get(t2) or [])]
            rem.sort(key=lambda x: getattr(x, "score", 0), reverse=True)
            for ev in rem:
                if len(result) >= limit:
                    break
                k = _evidence_seen_key(ev)
                if k in seen:
                    continue
                seen.add(k)
                result.append(ev)
            break
    if len(result) < limit:
        for ev in sorted(evidences, key=lambda x: getattr(x, "score", 0), reverse=True):
            if len(result) >= limit:
                break
            if ev in result:
                continue
            k = _evidence_seen_key(ev)
            if k in seen:
                continue
            seen.add(k)
            result.append(ev)
    return result[:limit]
