"""Gắn page_id/post_id từ __ALERT_META__ trong message cảnh báo giám sát."""

import json

from backend.api.alerts import ALERT_META_MARKER, extract_page_monitor_alert_meta


def test_extract_meta_roundtrip():
    meta = {"monitor_page_id": 42, "monitor_post_id": 9001, "post_url": "https://www.youtube.com/watch?v=abc", "kind": "youtube_video"}
    msg = f"Human text\n{ALERT_META_MARKER}{json.dumps(meta, ensure_ascii=False)}"
    out = extract_page_monitor_alert_meta(msg)
    assert out["monitor_page_id"] == 42
    assert out["monitor_post_id"] == 9001
    assert "youtube.com" in out["post_url"]


def test_extract_meta_missing():
    assert extract_page_monitor_alert_meta("no meta here") == {}
