from types import SimpleNamespace

from backend.api import crawl


def test_tuoitre_fourth_feed_is_used_for_direct_candidates(monkeypatch):
    monkeypatch.setattr(
        crawl,
        "VN_NEWS_RSS_FEEDS",
        {
            "tuoitre.vn": [
                "https://tuoitre.vn/rss/tin-moi-nhat.rss",
                "https://tuoitre.vn/rss/thoi-su.rss",
                "https://tuoitre.vn/rss/the-gioi.rss",
                "https://tuoitre.vn/rss/kinh-doanh.rss",
            ]
        },
    )

    entry = {
        "title": "Giá điện tăng, thị trường năng lượng chịu áp lực",
        "link": "https://tuoitre.vn/gia-dien-thi-truong-nang-luong-2026.htm",
        "summary": "Chính sách giá điện và năng lượng tác động trực tiếp đến doanh nghiệp.",
    }

    def fake_parse_feed(url: str, timeout: int = 4):
        if "kinh-doanh.rss" in url:
            return SimpleNamespace(entries=[entry])
        return SimpleNamespace(entries=[])

    monkeypatch.setattr(crawl, "_parse_feed_with_timeout", fake_parse_feed)

    out = crawl._fetch_direct_news_feed_candidates(
        "Chính sách giá điện và năng lượng",
        hosts=["tuoitre.vn"],
        limit=10,
    )

    assert out, "Expected at least one candidate from TuoiTre kinh-doanh feed"
    assert out[0]["url"] == entry["link"]


def test_select_rss_top_urls_returns_tuoitre_energy_article(monkeypatch):
    monkeypatch.setattr(
        crawl,
        "VN_NEWS_RSS_FEEDS",
        {"tuoitre.vn": ["https://tuoitre.vn/rss/kinh-doanh.rss"]},
    )
    monkeypatch.setattr(crawl, "_fetch_news_candidates_from_bing_news_rss", lambda *args, **kwargs: [])
    monkeypatch.setattr(crawl, "_fetch_web_candidates_from_bing_html", lambda *args, **kwargs: [])
    monkeypatch.setattr(crawl, "_fetch_web_candidates_from_duckduckgo", lambda *args, **kwargs: [])

    def fake_parse_feed(url: str, timeout: int = 4):
        return SimpleNamespace(
            entries=[
                {
                    "title": "Doanh nghiệp lo ngại biến động giá điện",
                    "link": "https://tuoitre.vn/doanh-nghiep-lo-ngai-bien-dong-gia-dien-2026.htm",
                    "summary": "Năng lượng và giá điện là trọng tâm chính sách năm 2026.",
                }
            ]
        )

    monkeypatch.setattr(crawl, "_parse_feed_with_timeout", fake_parse_feed)

    _, urls = crawl._select_rss_news_top_urls(
        topic_query="Chính sách giá điện và năng lượng",
        news_hosts=["tuoitre.vn"],
        news_scope="auto",
        top_n=5,
    )

    assert urls, "Expected non-empty URLs for TuoiTre energy topic"
    assert "gia-dien" in urls[0]
