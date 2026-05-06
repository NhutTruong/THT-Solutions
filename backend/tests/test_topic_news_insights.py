import json
from datetime import datetime, timedelta

from backend.api.news import _confidence_payload, _keyword_insight_pack


class _TopicStub:
    def __init__(self):
        self.main_keyword = "giá điện"
        self.related_keywords = json.dumps(["năng lượng", "hóa đơn điện"], ensure_ascii=False)


class _ArticleStub:
    def __init__(self, title: str, summary: str, sentiment: str, source: str):
        self.title = title
        self.summary = summary
        self.content = ""
        self.sentiment = sentiment
        self.source = source
        self.created_at = datetime.utcnow() - timedelta(hours=1)


def test_keyword_pack_handles_rising_and_split():
    topic = _TopicStub()
    current = [
        _ArticleStub("Giá điện tăng theo quý", "Năng lượng và hóa đơn điện", "negative", "tuoitre"),
        _ArticleStub("Năng lượng tái tạo giảm áp lực", "Giá điện ổn định hơn", "positive", "vnexpress"),
    ]
    previous = [
        _ArticleStub("Thị trường điện tuần trước", "Giá điện", "neutral", "vnexpress"),
    ]
    pack = _keyword_insight_pack(current, previous, topic)
    assert "top_keywords_current" in pack
    assert "rising_keywords" in pack
    assert "keyword_sentiment_split" in pack
    assert isinstance(pack["top_keywords_current"], list)


def test_confidence_payload_levels():
    low = _confidence_payload(sample_size=3, source_diversity=1, ai_used=False)
    high = _confidence_payload(sample_size=80, source_diversity=12, ai_used=True)
    assert low["level"] in {"low", "medium", "high"}
    assert high["score"] >= low["score"]
