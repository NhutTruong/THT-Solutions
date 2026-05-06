"""Cờ cảnh báo chủ đề + snapshot hạ tầng (không cần DB)."""

from backend.services.topic_alert_engine import internal_alert_health_snapshot


def test_internal_alert_health_snapshot_shape():
    snap = internal_alert_health_snapshot()
    assert "background_jobs_enabled" in snap
    assert "alert_scheduler_enabled" in snap
    assert "effective_min_count_scheduler" in snap
    assert "alert_preview_mode" in snap
    assert "news_only_article_fallback_min" in snap
