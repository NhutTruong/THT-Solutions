"""Digest API: Gemini thất bại → rule-based fallback + cờ quota."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.models  # noqa: F401 — register metadata

from backend.api import digest as digest_mod
from backend.auth import get_current_active_user
from backend.config import settings
from backend.database import Base, get_db
from backend.models import Topic, User


@pytest.fixture()
def digest_client(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        pool_pre_ping=False,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()

    user = User(email="digest-test@test.local", hashed_password="x", is_active=True)
    db.add(user)
    db.flush()
    topic = Topic(
        user_id=user.id,
        name="Topic A",
        main_keyword="keyword",
        is_active=True,
    )
    db.add(topic)
    db.commit()
    db.refresh(user)

    monkeypatch.setattr(
        digest_mod,
        "gemini_generate_with_meta",
        lambda prompt: (
            "",
            {
                "ai_available": False,
                "ai_error_code": "rate_limited",
                "ai_rate_limited": True,
                "next_retry_at_iso": "2030-01-01T00:00:00Z",
            },
        ),
    )

    def override_db():
        try:
            yield db
        finally:
            pass

    mini = FastAPI()
    mini.include_router(digest_mod.router, prefix=settings.API_V1_PREFIX)

    mini.dependency_overrides[get_db] = override_db
    mini.dependency_overrides[get_current_active_user] = lambda: user

    digest_mod._DIGEST_RESPONSE_CACHE.clear()

    yield TestClient(mini)

    mini.dependency_overrides.clear()
    db.close()


def test_daily_digest_fallback_when_gemini_rate_limited(digest_client):
    r = digest_client.get("/api/v1/digest/daily", params={"hours": 24, "refresh": True})
    assert r.status_code == 200
    body = r.json()
    assert body["ai_available"] is False
    assert body["ai_rate_limited"] is True or body["ai_error_code"] == "rate_limited"
    assert len(body.get("ai_briefing") or "") > 20
    assert body["total_topics"] >= 1
