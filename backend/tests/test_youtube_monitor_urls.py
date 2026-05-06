"""Kiểm tra chuẩn hoá URL YouTube cho giám sát (kênh + video)."""

from backend.services.youtube_service import (
    extract_video_id,
    normalize_youtube_video_watch_url,
)


def test_extract_video_id_watch_query():
    vid = extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert vid == "dQw4w9WgXcQ"


def test_extract_video_id_short():
    vid = extract_video_id("https://youtu.be/dQw4w9WgXcQ?t=12")
    assert vid == "dQw4w9WgXcQ"


def test_normalize_watch_url():
    assert normalize_youtube_video_watch_url("dQw4w9WgXcQ") == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_channel_url_not_treated_as_video_id():
    assert extract_video_id("https://www.youtube.com/@SomeHandle") is None
