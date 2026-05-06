"""OG meta extraction — regression: no shadowing of html module."""

from backend.services.social_adapter_service import _extract_og_description, _extract_og_title


def test_extract_og_description_basic():
    sample = '''<!DOCTYPE html><html><head>
<meta property="og:description" content="Caption &amp; text &lt;b&gt;ok&lt;/b&gt; for post." />
</head><body></body></html>'''
    out = _extract_og_description(sample)
    assert "Caption" in out and "text" in out
    assert "&amp;" not in out  # html_lib.unescape applied


def test_extract_og_description_empty_safe():
    assert _extract_og_description("") == ""
    assert _extract_og_description("no meta here") == ""


def test_extract_og_description_does_not_raise_on_garbage():
    assert _extract_og_description("<broken") == ""


def test_extract_og_title_basic():
    sample = '<meta property="og:title" content="My &quot;Title&quot;" />'
    assert "Title" in _extract_og_title(sample)
