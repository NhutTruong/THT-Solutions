"""Unit tests for URL media extraction heuristics."""

from backend.utils.url_media_heuristics import extract_url_media


def test_og_image_priority_over_noise():
    html = """
    <html><head>
    <meta property="og:image" content="https://scontent.xx.fbcdn.net/v/t39.30808-6/123_n.jpg?_nc_cat=1" />
    </head><body>
    <img src="https://static.xx.fbcdn.net/rsrc.php/v4/yO/r/emoji.png" />
    </body></html>
    """
    media = extract_url_media("facebook", "", html, extra_image_urls=None, max_items=10)
    urls = [m["url"] for m in media]
    assert any("scontent" in u for u in urls)
    assert not any("rsrc.php" in u or "emoji" in u for u in urls)


def test_drops_data_uri_and_tiny_dimensions():
    md = "![](data:image/png;base64,AAAA) ![](https://scontent-ssp.xx.fbcdn.net/v/t1.15752-9/456.jpg)"
    media = extract_url_media("facebook", md, "", max_items=5)
    assert all(not m["url"].startswith("data:") for m in media)


def test_instagram_requires_cdn_for_dom():
    html = '<img src="https://example.com/unrelated.png" />'
    media = extract_url_media("instagram", "", html, max_items=5)
    assert media == [] or "cdninstagram" in media[0]["url"].lower()


def test_news_skips_ui_alt_and_non_tt_cdn_on_tuoitre():
    md = (
        '![thông tin tài khoản](https://cdn1.tuoitre.vn/a.jpg)\n'
        '![](https://random.example.com/photo.jpg)'
    )
    media = extract_url_media(
        "news",
        md,
        "",
        reading_order=True,
        page_url="https://tuoitre.vn/test.htm",
        max_items=10,
    )
    assert not any("random.example" in m["url"] for m in media)


def test_news_tuoitre_keeps_own_cdn_with_dimensions():
    md = "![](https://cdn1.tuoitre.vn/zoom/630_420/abc123.jpg)"
    media = extract_url_media(
        "news",
        md,
        "",
        reading_order=True,
        page_url="https://tuoitre.vn/b.htm",
        max_items=5,
    )
    assert len(media) == 1 and "tuoitre" in media[0]["url"]
