from backend.api.dashboard import _build_ai_brief, _confidence_and_coverage


def test_confidence_coverage_low_data():
    c = _confidence_and_coverage(total_items=5, sources=1, window_days=30)
    assert c["confidence_level"] in {"low", "medium", "high"}
    assert c["coverage_24h_pct"] >= 0


def test_confidence_coverage_high_data():
    c = _confidence_and_coverage(total_items=500, sources=20, window_days=30)
    assert c["confidence_score"] > 0.7
    assert c["coverage_7d_pct"] >= c["coverage_24h_pct"]


def test_ai_brief_fallback_when_small_sample():
    b = _build_ai_brief(
        total_items=8,
        negative_count=4,
        risk_level="HIGH",
        open_alerts=2,
        top_topic_name="Điện năng",
        trend_delta_pct=12.0,
    )
    lines = b.get("daily_executive_brief") or []
    assert b.get("source") == "rule_based"
    assert len(lines) >= 6
    assert any("dữ liệu còn mỏng" in line.lower() for line in lines)
