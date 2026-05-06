"""Phân loại chủ đề chỉ báo/tin — báo điện tử thuần vs có MXH/YouTube."""
from __future__ import annotations

import json
from typing import Any

# Các platform “thương hiệu / cộng đồng” — giữ luồng sentiment & cảnh báo như hiện tại.
_SOCIAL_OR_VIDEO_PLATFORM_IDS = frozenset({
    "facebook",
    "fb",
    "instagram",
    "tiktok",
    "youtube",
    "reddit",
    "zalo",
    "twitter",
    "x",
})


def parse_monitor_platforms(topic: Any) -> list[str]:
    raw = getattr(topic, "monitor_platforms", None)
    if not raw:
        return ["news"]
    if isinstance(raw, list):
        pl = raw
    else:
        try:
            pl = json.loads(raw)
        except Exception:
            pl = ["news"]
    out = [str(p).strip().lower() for p in (pl or []) if str(p).strip()]
    return out if out else ["news"]


def topic_is_news_electronic_only(topic: Any) -> bool:
    """
    True khi chủ đề chỉ giám sát báo điện tử/RSS tin (không bật Facebook, YouTube, …).
    Với chủ đề này: không dùng sentiment bài báo làm chỉ báo “rủi ro báo”; chỉ dùng
    khối lượng tin + nhãn model trên BL (nếu có) để mô tả diễn biến KG mạng.
    """
    pl = parse_monitor_platforms(topic)
    if "news" not in pl:
        return False
    return not bool(_SOCIAL_OR_VIDEO_PLATFORM_IDS.intersection(pl))


def topic_narrative_profile(topic: Any) -> str:
    return "official_news" if topic_is_news_electronic_only(topic) else "mixed"

