"""Phân tích cảnh báo nóng theo comment (mẫu, cache, heuristic/LLM)."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database import Base
from backend.models import MonitoredPage, MonitoredPost, PageComment, User
from backend.services import heat_alert_insight_service as his
from backend.services.heat_alert_insight_service import batch_diagnostic_previews, get_heat_alert_insight


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False})
    import backend.models  # noqa: F401 — register models

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    yield session

    session.close()


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _seed_post_with_comments(session, *, n_comment: int, neg_ratio=0.6):
    u = User(email="heat@test.local", hashed_password="x")
    session.add(u)
    session.flush()
    pg = MonitoredPage(user_id=u.id, name="Kênh test", url="https://yt.test/x", normalized_url="https://yt.test/x")
    session.add(pg)
    session.flush()
    pst = MonitoredPost(
        page_id=pg.id,
        post_url="https://youtube.com/watch?v=demoHeat",
        content_text=None,
        total_comments=n_comment,
    )
    session.add(pst)
    session.flush()
    sentiments = []
    ng = max(1, round(n_comment * neg_ratio))
    for _ in range(ng):
        sentiments.append("negative")
    while len(sentiments) < n_comment:
        sentiments.append("neutral")
    for i, s in enumerate(sentiments):
        text = {
            "negative": (
                "Nội dung không kiểm chứng nguồn và thiếu số liệu khiến khó tin cậy và gây hiểu nhầm,"
                + f" chỉ số thứ {i}"
            ),
            "neutral": f"Đúng chủ đề nhưng cần thêm ví dụ minh họa rõ hơn, thứ {i}",
            "positive": f"Hình ảnh và tốc độ cập nhật được khen và rõ ràng, thứ {i}",
        }.get(s, "neutral nhẹ")
        c = PageComment(
            post_id=pst.id,
            comment_text=text,
            sentiment=s,
            comment_hash=_h(text),
            created_at=datetime.now(timezone.utc),
        )
        session.add(c)
    session.commit()
    return int(u.id), int(pst.id)


def test_insufficient_comments_returns_status(db_session):
    uid, pst_id = _seed_post_with_comments(db_session, n_comment=2)
    out = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=True)
    assert out.status == "insufficient_data"
    joined = (out.main_hypothesis + "\n" + out.sample_note).lower()
    assert "mỏng" in joined or "dữ liệu" in joined
    assert out.positives_gap_reason


def test_enough_data_heuristic(monkeypatch, db_session):
    uid, pst_id = _seed_post_with_comments(db_session, n_comment=10, neg_ratio=0.7)

    def _no_llm(_prompt):
        return None

    monkeypatch.setattr(his, "_gemini_generate", _no_llm)
    out = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=True)
    assert out.status == "ok"
    assert out.generation_state == "heuristic_live"
    assert len(out.evidence_themes) >= 1
    assert out.next_steps
    pmap = batch_diagnostic_previews(db_session, uid, [pst_id])
    assert pst_id in pmap


def test_llm_snapshot_parsed_and_ttl_cache(monkeypatch, db_session):
    uid, pst_id = _seed_post_with_comments(db_session, n_comment=8, neg_ratio=0.625)

    def _fake(prompt: str):  # noqa: ARG001
        return json.dumps(
            {
                "main_hypothesis": "Trong mẫu có thể có xu hướng nêu khía cạnh kiểm chứng; không khẳng định nguyên nhân.",
                "evidence_themes": [
                    {"theme": "thiếu kiểm chứng", "approx_freq_label": "ước ~40% tiêu cực trong mẫu", "snippets": ["Thiếu nguồn rõ ràng."]}
                ],
                "positives": [],
                "next_steps": ["Ghim bình luận đính chính ngắn.", "Bổ sung nguồn trong mô tả.", "Làm clip FAQ."],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(his, "_gemini_generate", _fake)
    monkeypatch.setattr(his, "CACHE_TTL", timedelta(days=365))

    a = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=True)
    assert a.status == "ok"
    assert a.generation_state == "live"
    assert any("thiếu" in (t.theme or "").lower() for t in a.evidence_themes)

    b = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=False)
    assert b.status == "ok"
    assert b.generation_state == "fresh_cache"


def test_stale_cache_flag(monkeypatch, db_session):
    uid, pst_id = _seed_post_with_comments(db_session, n_comment=9, neg_ratio=0.55)
    monkeypatch.setattr(his, "_gemini_generate", lambda _p: None)
    monkeypatch.setattr(his, "CACHE_TTL", timedelta(seconds=0))

    first = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=True)
    assert first.status == "ok"
    stale = get_heat_alert_insight(db_session, user_id=uid, post_id=pst_id, window_days=7, refresh=False)
    assert stale.stale is True
    assert stale.generation_state == "stale_cache"


def test_post_not_owned_returns_error(db_session):
    uid1, pst_id = _seed_post_with_comments(db_session, n_comment=6)
    out = get_heat_alert_insight(db_session, user_id=uid1 + 99, post_id=pst_id, window_days=7, refresh=False)
    assert out.status == "error"
