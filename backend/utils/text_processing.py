import hashlib
import re
import unicodedata
from typing import Iterable

from bs4 import BeautifulSoup


_STOPWORDS = {
    "và", "là", "của", "cho", "với", "trong", "khi", "một", "những", "được", "đang", "này",
    "đó", "từ", "tại", "theo", "đến", "trên", "dưới", "nhiều", "không", "có", "vì", "do",
    "về", "sau", "trước", "như", "đã", "sẽ", "còn", "vào", "ra", "lại", "xem", "thêm",
    "đăng", "tin", "bài", "clip", "video", "ảnh", "phần", "mục", "chuyên", "trang",
}

# Fragments thường gặp khi crawl Facebook (URL, domain, tracking) — không phải từ khóa chủ đề
_KEYWORD_BLOCKLIST = {
    "http", "https", "www", "com", "net", "org", "html", "php", "src", "href",
    "facebook", "fbcdn", "scontent", "lookaside", "fna", "fbid", "story", "posts",
    "permalink", "comment", "photo", "video", "share", "refid", "mbasic", "web",
    "pfbid", "cft", "binh", "chia", "utm", "source", "locale", "notif",
}

_NOISE_KEYWORDS = {
    "đăng nhập", "đăng ký", "liên hệ", "quảng cáo", "tin mới nhất", "xem thêm",
    "chia sẻ", "theo dõi", "chính sách", "điều khoản", "bình luận", "gửi bài",
    "trở về trang chủ", "báo giá", "tuyển dụng", "bản quyền", "hotline",
    "mục lục", "menu", "tải ứng dụng", "mới nhất", "xem nhiều", "trang chủ",
    "đặt báo", "thông tin tòa soạn", "điều khoản bảo mật", "liên hệ quảng cáo",
    "đăng ký email", "tải app", "vào tuổi trẻ sao", "thoát tuổi trẻ sao",
    "cài đặt tài khoản", "tin đã lưu", "lịch sử giao dịch", "dành cho bạn",
    "đọc ngay", "đang tải dữ liệu", "không tìm thấy đường dẫn",
    "ẩn danh đăng bài", "tác giả",
    "admicro", "ad will close", "powered by:",
}


def parse_sensitive_keywords(raw: str) -> list[str]:
    return [item.strip().lower() for item in raw.split(",") if item.strip()]

_NEGATIVE_HINTS = {
    "tiêu cực", "bức xúc", "phẫn nộ", "đình trệ", "bất cập", "bất ổn", "thất vọng",
    "gây tranh cãi", "khủng hoảng", "tệ", "xấu", "suy giảm", "tụt", "lừa", "giả",
    "thiệt hại", "tai nạn", "vi phạm", "khiếu nại", "tố cáo", "bất bình",
}


def normalize_unicode(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFC", text)
    return re.sub(r"\s+", " ", normalized).strip()


def strip_html(text: str) -> str:
    if not text:
        return ""
    soup = BeautifulSoup(text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text(" ", strip=True)


def _fb_markdown_line_is_junk(line: str) -> bool:
    """Dòng rác từ crawl Facebook: CDN ảnh, tracking, alt ảnh placeholder."""
    if not line or len(line) > 8000:
        return len(line) > 8000
    low = line.lower()
    if "scontent" in low and ("fbcdn" in low or "fna" in low or ".jpg" in low or ".png" in low):
        return True
    if "external." in low and "fbcdn" in low:
        return True
    if "static.xx.fbcdn" in low:
        return True
    if "&nc_cat=" in low or "&amp;nc_cat=" in low or "ccb=1-" in low:
        return True
    if "[0]=" in line and re.search(r"\bAZ[A-Za-z0-9_-]{10,}", line):
        return True
    if "có thể là hình ảnh" in low and ("http" in low or len(line) > 120):
        return True
    if line.count("http") >= 2 and len(line) > 150:
        return True
    if re.match(r"^[\s\[|{\\_]+$", line):
        return True
    return False


def strip_social_markdown_noise(markdown: str) -> str:
    """Bỏ dòng rác (CDN, query tracking, placeholder ảnh) trước khi chuyển markdown → text."""
    if not markdown:
        return ""
    lines = markdown.splitlines()
    kept = [ln for ln in lines if not _fb_markdown_line_is_junk(ln)]
    return "\n".join(kept)


def markdown_to_text(markdown: str) -> str:
    if not markdown:
        return ""
    cleaned = re.sub(r"```.*?```", " ", markdown, flags=re.DOTALL)
    cleaned = re.sub(r"!\[[^\]]*\]\([^\)]*\)", " ", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", cleaned)
    # Bỏ URL thô (thường là tracking / ảnh, không phải nội dung bài)
    cleaned = re.sub(r"https?://[^\s\)\]\"']+", " ", cleaned)
    cleaned = cleaned.replace("#", " ")
    cleaned = re.sub(r"[`*_>]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _looks_like_nav(line: str) -> bool:
    if not line:
        return False
    lower = line.lower()
    if "javascript:" in lower:
        return True
    if lower.startswith(("mới nhất", "xem nhiều", "trang chủ", "tất cả")):
        return True
    tokens = line.split()
    if len(tokens) >= 12 and not any(ch in line for ch in ".!?"):
        short_ratio = sum(1 for t in tokens if len(t) <= 3) / len(tokens)
        if short_ratio >= 0.45:
            return True
    if line.count("•") >= 2:
        return True
    return False


def _is_noise_sentence(sentence: str) -> bool:
    lower = sentence.lower()
    if "javascript:" in lower:
        return True
    if "scontent." in lower and "fbcdn" in lower:
        return True
    if "facebook.com/" in lower and ("comment_id=" in lower or "story_fbid=" in lower) and len(sentence) > 200:
        return True
    if sum(1 for c in sentence if c in "&=?%") >= 8 and len(sentence) > 80:
        return True
    if "ảnh:" in lower or "liên quan" in lower:
        return True
    if any(keyword in lower for keyword in _NOISE_KEYWORDS):
        # Allow longer sentences even if they contain a keyword
        if len(sentence) < 80 or len(sentence.split()) < 10:
            return True
    if _looks_like_nav(sentence):
        return True
    words = [w for w in sentence.split() if any(ch.isalpha() for ch in w)]
    if len(words) >= 3:
        upperish = sum(1 for w in words if w.isupper())
        if upperish / len(words) >= 0.8:
            return True
    nk = sum(1 for k in _NOISE_KEYWORDS if k in lower)
    punct = sentence.count(".") + sentence.count("!") + sentence.count("?")
    if len(sentence) > 900 and punct < 2 and nk >= 5:
        return True
    return False


def slice_news_reader_zone(text: str) -> str:
    """
    Cắt phần đầu (menu/quảng cáo) và phần cuối (khung BL / game hóa) thường dính khi crawl báo VN.
    """
    if not text:
        return ""
    t = text.strip()
    m = re.search(r"\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}\s+GMT", t)
    if m and m.start() > 100:
        t = t[m.start() :].strip()
    end_markers = (
        "Bình luận (",
        "Gửi bình luận",
        "Tối đa: 1500 ký tự",
        "Được quan tâm nhất",
        "Email: tto@",
        "Hotline: 0918",
        "Nạp thêm sao",
        "Tặng sao thành công",
        "Tin cùng chuyên mục",
    )
    cut = len(t)
    for marker in end_markers:
        i = t.find(marker)
        if i != -1 and i > 200:
            cut = min(cut, i)
    t = t[:cut].strip()

    noise_prefix = (
        "Admicro AdX",
        "Xin chào",
        "Cài đặt tài khoản",
        "Bình luận của bạn",
    )
    for prefix in noise_prefix:
        if t.startswith(prefix):
            np = t.find(". ")
            if np != -1 and np < 1200:
                t = t[np + 2 :].strip()
            break
    return t


def _markdown_para_chunks(markdown: str) -> list[str]:
    """Tách markdown thành các khối đoạn (trước khi markdown_to_text làm phẳng toàn bài)."""
    md = (markdown or "").strip()
    if not md:
        return []
    parts = re.split(r"\n{2,}", md)
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) >= 2:
        return parts
    lines = md.splitlines()
    buckets: list[str] = []
    cur: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur:
                buckets.append("\n".join(cur))
                cur = []
            continue
        cur.append(s)
    if cur:
        buckets.append("\n".join(cur))
    if len(buckets) >= 3:
        return buckets
    return [md]


def clean_article_text(
    markdown: str,
    *,
    strip_social_noise: bool = True,
    preserve_paragraphs: bool = True,
) -> str:
    """
    Làm sạch nội dung bài viết từ markdown Crawl4AI.
    preserve_paragraphs=True (mặc định): giữ xuống dòng giữa đoạn để bố cục giống báo.
    preserve_paragraphs=False: gộp một dòng (hành vi cũ — dễ thành “tường chữ”).
    """
    if not markdown:
        return ""
    if strip_social_noise:
        markdown = strip_social_markdown_noise(markdown)

    if not preserve_paragraphs:
        plain = markdown_to_text(markdown)
        plain = normalize_unicode(plain)
        plain = slice_news_reader_zone(plain)
        if not plain:
            return ""
        sentences = split_sentences(plain)
        if not sentences:
            return plain
        kept = [s for s in sentences if not _is_noise_sentence(s)]
        return " ".join(kept).strip()

    chunks = _markdown_para_chunks(markdown)
    paras_plain: list[str] = []
    for chunk in chunks:
        plain = markdown_to_text(chunk)
        plain = normalize_unicode(plain)
        if plain.strip():
            paras_plain.append(plain.strip())
    text = "\n\n".join(paras_plain)
    text = slice_news_reader_zone(text)
    if not text.strip():
        return ""

    blocks = [b.strip() for b in re.split(r"\n{2,}", text) if b.strip()]
    rebuilt: list[str] = []
    for block in blocks:
        sentences = split_sentences(block)
        kept = [s for s in sentences if not _is_noise_sentence(s)]
        if kept:
            rebuilt.append(" ".join(kept))

    if len(rebuilt) == 1 and len(rebuilt[0]) > 500:
        sentences = split_sentences(rebuilt[0])
        kept = [s for s in sentences if not _is_noise_sentence(s)]
        if len(kept) >= 8:
            rebuilt = []
            grp: list[str] = []
            for s in kept:
                grp.append(s)
                if len(grp) >= 3:
                    rebuilt.append(" ".join(grp))
                    grp = []
            if grp:
                rebuilt.append(" ".join(grp))

    return "\n\n".join(rebuilt).strip()


_UI_LINE_FB = re.compile(
    r"^\s*(log in|sign up|sign in|cookie|đăng nhập|đăng ký|forgot password|"
    r"quên mật khẩu|meta ai|notifications|messenger|marketplace|reels|groups|watch|friends)\s*$",
    re.I,
)


def clean_facebook_article_text(markdown: str) -> str:
    """
    Bài Facebook thường ngắn, nhiều dòng UI; tránh lọc quá mạnh như báo chí.
    """
    if not markdown:
        return ""
    plain = markdown_to_text(markdown)
    plain = normalize_unicode(plain)
    if not plain:
        return ""
    parts: list[str] = []
    for block in re.split(r"[\n\r]+", plain):
        line = block.strip()
        if len(line) < 2:
            continue
        if _UI_LINE_FB.match(line):
            continue
        parts.append(line)
    out = " ".join(parts).strip()
    if len(out) < 15:
        out = normalize_unicode(re.sub(r"\s+", " ", plain))[:12000]
    return out[:12000]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def split_sentences(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?<=[\.\!\?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    cleaned = normalize_unicode(text).lower()
    tokens = re.findall(r"[a-z0-9\u00c0-\u1ef9]{3,}", cleaned)
    freq: dict[str, int] = {}
    for token in tokens:
        if token in _STOPWORDS or token in _KEYWORD_BLOCKLIST:
            continue
        freq[token] = freq.get(token, 0) + 1
    ranked = sorted(freq.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _ in ranked[:limit]]


def extract_negative_sentences(
    text: str,
    limit: int = 3,
    hints: Iterable[str] = _NEGATIVE_HINTS,
) -> list[str]:
    sentences = split_sentences(text)
    if not sentences:
        return []
    results: list[str] = []
    for sentence in sentences:
        lower = sentence.lower()
        if any(hint in lower for hint in hints):
            results.append(sentence)
            if len(results) >= limit:
                return results
    return results
