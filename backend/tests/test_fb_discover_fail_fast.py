"""Facebook discover: login wall + không cookie → fail-fast, không chờ Crawl4AI."""
from __future__ import annotations

import pytest

from backend.config import settings

import backend.services.page_monitor_service as pms


def test_discover_fail_fast_login_wall_no_cookie(monkeypatch):
    monkeypatch.setattr(pms, "_fetch_mbasic_html", lambda url, timeout=20: (None, "login_wall"))
    monkeypatch.setattr(pms, "_fb_has_auth_credentials", lambda: False)

    posts, meta = pms.discover_posts_from_page("SomePageSlug", max_posts=10)
    assert posts == []
    assert meta.get("error_code") == "login_wall"
    assert meta.get("needs_cookie") is True


def test_empty_storage_json_not_credentials(tmp_path, monkeypatch):
    path = tmp_path / "empty_state.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "FACEBOOK_STORAGE_STATE", str(path))
    monkeypatch.setattr(settings, "FACEBOOK_COOKIE", "")
    assert pms._fb_has_auth_credentials() is False


def test_login_wall_caps_crawl4ai_timeout(monkeypatch):
    recorded: list[int] = []

    def spy(page_slug: str, max_posts: int = 10, *, timeout: int = 120):
        recorded.append(timeout)
        return []

    monkeypatch.setattr(pms, "_fetch_mbasic_html", lambda url, timeout=20: (None, "login_wall"))
    monkeypatch.setattr(pms, "_fb_has_auth_credentials", lambda: True)
    monkeypatch.setattr(pms, "_discover_posts_via_crawl4ai", spy)
    monkeypatch.setattr(settings, "PAGE_MONITOR_LOGIN_WALL_C4AI_TIMEOUT", 35)
    monkeypatch.setattr(settings, "REPUTA_FACEBOOK_BROWSER_CRAWL", True)

    pms.discover_posts_from_page("Slug", max_posts=5, crawl4ai_timeout=200)
    assert recorded == [35]


def test_discover_mbasic_ok(monkeypatch):
    html = (
        '<html><head><title>Test Page</title></head><body>'
        + "x" * 400
        + '<a href="/SomeSlug/posts/12345678901234567">p</a>'
        + "</body></html>"
    )
    monkeypatch.setattr(pms, "_fetch_mbasic_html", lambda url, timeout=20: (html, ""))

    posts, meta = pms.discover_posts_from_page("SomeSlug", max_posts=5)
    assert isinstance(posts, list)
    assert len(posts) >= 1
    assert meta.get("error_code") is None
