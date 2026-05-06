"""Lọc chủ đề vàng vs nhiễu giáo dục — không import crawl.py (phụ thuộc nhẹ)."""

from backend.utils.topic_market_filters import (
    text_implies_education_admissions_noise,
    topic_implies_gold_market,
)


def test_gold_topic_markers_detect_query():
    assert topic_implies_gold_market("Theo dõi giá vàng SJC và tỷ giá")
    assert topic_implies_gold_market("ty gia vang the gioi")
    assert not topic_implies_gold_market("bóng đá Việt Nam")


def test_education_noise_without_gold_signals():
    t = "Hà Nội: Tỷ lệ chọi vào lớp 10 công lập tăng kỷ lục năm 2025"
    assert text_implies_education_admissions_noise(t)
    t2 = "Giá vàng miếng SJC tăng nhẹ phiên sáng"
    assert not text_implies_education_admissions_noise(t2)


def test_gold_topic_plus_edu_text_is_rejection_combo():
    """Hai lớp AND trong crawler: chủ đề vàng + tiêu đề kiểu tuyển sinh → loại."""
    q = "giá vàng miếng SJC tỷ giá"
    bad = "Tuyển sinh lớp 10: tỷ lệ chọi vào trường top cao bất ngờ"
    assert topic_implies_gold_market(q) and text_implies_education_admissions_noise(bad)
    good = "Thị trường vàng: giá miếng SJC neo quanh 89 triệu đồng/lượng"
    assert topic_implies_gold_market(q) and not text_implies_education_admissions_noise(good)
