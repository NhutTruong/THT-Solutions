"""
Rule lọc chủ đề thị trường vàng vs nhiễu giáo dục / tuyển sinh (trùng từ \"vàng\").
Tách khỏi crawl.py để test nhẹ và tái sử dụng.
"""

from __future__ import annotations

import unicodedata


def _fold_text(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def topic_implies_gold_market(topic_query: str) -> bool:
    """Chủ đề giá vàng / SJC / kim loại — cần gắt với bài giáo dục."""
    t = _fold_text(topic_query or "")
    if not t:
        return False
    markers = (
        "gia vang",
        "ty gia vang",
        "vang sjc",
        "sjc",
        "thi truong vang",
        "thị trường vàng",
        "vang the gioi",
        "vàng thế giới",
        "ounce",
        "gold price",
        "kitco",
        "lao vang",
        "lạo vàng",
        "giao dich vang",
        "giao dịch vàng",
        "ty gia",
        "tỷ giá",
        "vang miec",
        "vàng miếng",
        "nhan 999",
        "nhẫn 999",
    )
    return any(m in t for m in markers)


def text_implies_education_admissions_noise(text: str) -> bool:
    """Tuyển sinh / lớp 10 / chọi… — không phải thị trường vàng."""
    c = _fold_text(text or "")
    if not c:
        return False
    gold_signals = (
        "sjc",
        "vang miec",
        "gia vang",
        "thi truong vang",
        "usd/ounce",
        "luong vang",
        "kitco",
        "vang the gioi",
    )
    hit_gold = any(m in c for m in gold_signals)
    edu_markers = (
        "lop 10",
        "lớp 10",
        "tuyen sinh 10",
        "tuyển sinh 10",
        "thi vao lop 10",
        "thi vào lớp 10",
        "ty le choi",
        "tỷ lệ chọi",
        "chọi vào lớp",
        "choi vao lop",
        "tuyen sinh dau cap",
        "tuyển sinh đầu cấp",
        "thi tot nghiep thpt",
        "thi tốt nghiệp thpt",
        "hoc sinh gioi quoc gia",
        "học sinh giỏi quốc gia",
        "olympic quoc te",
        "điểm chuẩn lớp 10",
        "diem chuan lop 10",
        "danh hieu hoc sinh",
        "danh hiệu học sinh",
        "vang danh hieu",
        "vàng danh hiệu",
    )
    hit_edu = any(m in c for m in edu_markers)
    return hit_edu and not hit_gold
