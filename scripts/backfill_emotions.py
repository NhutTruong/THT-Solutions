"""
Backfill script: chạy một lần để gán nhãn Emotion cho tất cả
NewsArticle và Comment đã có trong database.

Cách chạy:
    cd d:\Reputa-Demo
    python -m scripts.backfill_emotions
"""
from __future__ import annotations

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database import SessionLocal
from backend.models import NewsArticle, Comment
from backend.services.ml_service import ml_service

BATCH = 200  # xử lý N bản ghi mỗi lần commit


def backfill_articles(db):
    total = db.query(NewsArticle).filter(NewsArticle.emotion_label == None).count()
    print(f"[Backfill] Tổng bài viết cần gán emotion: {total}")
    processed = 0
    while True:
        rows = (
            db.query(NewsArticle)
            .filter(NewsArticle.emotion_label == None)
            .limit(BATCH)
            .all()
        )
        if not rows:
            break
        for article in rows:
            text = (article.title or "") + " " + (article.content or "")[:512]
            result = ml_service.detect_emotion(text)
            article.emotion_label = result["label"]
        db.commit()
        processed += len(rows)
        print(f"  → {processed}/{total} bài viết đã xử lý")
    print(f"[Backfill] Hoàn thành bài viết. Tổng: {processed}")


def backfill_comments(db):
    total = db.query(Comment).filter(Comment.emotion_label == None).count()
    print(f"[Backfill] Tổng bình luận cần gán emotion: {total}")
    processed = 0
    while True:
        rows = (
            db.query(Comment)
            .filter(Comment.emotion_label == None)
            .limit(BATCH)
            .all()
        )
        if not rows:
            break
        for comment in rows:
            result = ml_service.detect_emotion(comment.comment_text or "")
            comment.emotion_label = result["label"]
        db.commit()
        processed += len(rows)
        print(f"  → {processed}/{total} bình luận đã xử lý")
    print(f"[Backfill] Hoàn thành bình luận. Tổng: {processed}")


if __name__ == "__main__":
    # Ensure the emotion_label column exists (safe-add)
    from backend.database import engine
    from sqlalchemy import text
    with engine.connect() as conn:
        for table, col in [("news_articles", "emotion_label"), ("comments", "emotion_label")]:
            try:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} VARCHAR(50)"))
                conn.commit()
                print(f"[DB] Đã thêm cột {col} vào {table}")
            except Exception:
                pass  # cột đã tồn tại

    db = SessionLocal()
    try:
        backfill_articles(db)
        backfill_comments(db)
    finally:
        db.close()
    print("\n✅ Backfill hoàn tất! Khởi động lại backend để thấy biểu đồ Emotion được cập nhật.")
