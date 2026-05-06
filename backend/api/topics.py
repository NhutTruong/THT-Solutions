"""
Topics API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List
import json

from backend.database import get_db
from backend.models import User, Topic, NewsArticle
from backend.schemas import TopicCreate, TopicUpdate, TopicOut, TopicMatchOut
from backend.utils.topic_monitoring_scope import topic_narrative_profile
from backend.utils.topic_rules import match_topic
from backend.auth import get_current_active_user

router = APIRouter(prefix="/topics", tags=["Topics"])


def topic_to_out(topic: Topic, news_count: int) -> TopicOut:
    """Convert Topic ORM -> TopicOut (fix JSON string issue)"""
    data = {
        **topic.__dict__,
        "related_keywords": json.loads(topic.related_keywords) if topic.related_keywords else [],
        "exclude_keywords": json.loads(topic.exclude_keywords) if topic.exclude_keywords else [],
        "intent_keywords": json.loads(topic.intent_keywords) if topic.intent_keywords else [],
        "monitor_platforms": json.loads(topic.monitor_platforms) if topic.monitor_platforms else [],
        "news_count": news_count,
        "narrative_profile": topic_narrative_profile(topic),
    }
    return TopicOut.model_validate(data)


@router.post("", response_model=TopicOut, status_code=201)
async def create_topic(
    topic_data: TopicCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    existing = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.main_keyword == topic_data.main_keyword,
        Topic.is_active == True
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Đã tồn tại chủ đề với từ khóa '{topic_data.main_keyword}'"
        )

    new_topic = Topic(
        user_id=current_user.id,
        name=topic_data.name,
        main_keyword=topic_data.main_keyword,
        related_keywords=json.dumps(topic_data.related_keywords or [], ensure_ascii=False),
        exclude_keywords=json.dumps(topic_data.exclude_keywords or [], ensure_ascii=False),
        category=topic_data.category,
        description=topic_data.description,
        negative_threshold=topic_data.negative_threshold if topic_data.negative_threshold is not None else 0.3,
        intent_keywords=json.dumps(topic_data.intent_keywords or [], ensure_ascii=False),
        monitor_platforms=json.dumps(topic_data.monitor_platforms or [], ensure_ascii=False),
        auto_monitor_enabled=bool(topic_data.auto_monitor_enabled),
        auto_monitor_interval_minutes=max(1, min(30, int(topic_data.auto_monitor_interval_minutes or 15))),
    )

    db.add(new_topic)
    db.commit()
    db.refresh(new_topic)

    news_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == new_topic.id
    ).scalar()

    return topic_to_out(new_topic, news_count)


@router.get("", response_model=List[TopicOut])
async def list_topics(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    include_inactive: bool = Query(False)
):
    query = db.query(Topic).filter(Topic.user_id == current_user.id)

    if not include_inactive:
        query = query.filter(Topic.is_active == True)

    topics = query.order_by(Topic.created_at.desc()).all()

    results = []
    for topic in topics:
        news_count = db.query(func.count(NewsArticle.id)).filter(
            NewsArticle.topic_id == topic.id
        ).scalar()
        results.append(topic_to_out(topic, news_count))

    return results


@router.get("/match", response_model=List[TopicMatchOut])
async def match_topics(
    text: str = Query(..., min_length=1),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    topics = db.query(Topic).filter(
        Topic.user_id == current_user.id,
        Topic.is_active == True
    ).all()

    results: List[TopicMatchOut] = []
    for topic in topics:
        related = json.loads(topic.related_keywords) if topic.related_keywords else []
        exclude = json.loads(topic.exclude_keywords) if topic.exclude_keywords else []

        ok, matched = match_topic(
            text=text,
            main_keyword=topic.main_keyword,
            related_keywords=related,
            exclude_keywords=exclude,
        )
        if ok:
            results.append(TopicMatchOut(
                id=topic.id,
                name=topic.name,
                main_keyword=topic.main_keyword,
                matched_keywords=matched,
            ))
    return results


@router.get("/{topic_id}", response_model=TopicOut)
async def get_topic(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    news_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic.id
    ).scalar()

    return topic_to_out(topic, news_count)


@router.put("/{topic_id}", response_model=TopicOut)
async def update_topic(
    topic_id: int,
    topic_data: TopicUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    if topic_data.name is not None:
        topic.name = topic_data.name
    if topic_data.main_keyword is not None:
        topic.main_keyword = topic_data.main_keyword
    if topic_data.related_keywords is not None:
        topic.related_keywords = json.dumps(topic_data.related_keywords, ensure_ascii=False)
    if topic_data.exclude_keywords is not None:
        topic.exclude_keywords = json.dumps(topic_data.exclude_keywords, ensure_ascii=False)
    if topic_data.category is not None:
        topic.category = topic_data.category
    if topic_data.description is not None:
        topic.description = topic_data.description
    if topic_data.is_active is not None:
        topic.is_active = topic_data.is_active
    if topic_data.negative_threshold is not None:
        topic.negative_threshold = topic_data.negative_threshold
    if topic_data.intent_keywords is not None:
        topic.intent_keywords = json.dumps(topic_data.intent_keywords, ensure_ascii=False)
    if topic_data.monitor_platforms is not None:
        topic.monitor_platforms = json.dumps(topic_data.monitor_platforms, ensure_ascii=False)
    if topic_data.auto_monitor_enabled is not None:
        topic.auto_monitor_enabled = topic_data.auto_monitor_enabled
    if topic_data.auto_monitor_interval_minutes is not None:
        topic.auto_monitor_interval_minutes = max(1, min(30, int(topic_data.auto_monitor_interval_minutes)))

    db.commit()
    db.refresh(topic)

    news_count = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.topic_id == topic.id
    ).scalar()

    return topic_to_out(topic, news_count)


@router.post("/{topic_id}/toggle-autopilot")
async def toggle_topic_autopilot(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Toggle auto_monitor_enabled for a topic."""
    import logging
    _logger = logging.getLogger("reputa_autopilot")

    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id,
    ).first()
    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    old_val = topic.auto_monitor_enabled
    topic.auto_monitor_enabled = not old_val
    db.commit()
    db.refresh(topic)

    _logger.info(
        f"[TOGGLE] Topic '{topic.name}' (id={topic.id}): "
        f"auto_monitor_enabled {old_val} -> {topic.auto_monitor_enabled}"
    )

    return {
        "topic_id": topic.id,
        "name": topic.name,
        "auto_monitor_enabled": topic.auto_monitor_enabled,
    }


@router.delete("/{topic_id}", status_code=204)
async def delete_topic(
    topic_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    topic = db.query(Topic).filter(
        Topic.id == topic_id,
        Topic.user_id == current_user.id
    ).first()

    if not topic:
        raise HTTPException(status_code=404, detail="Không tìm thấy chủ đề")

    topic.is_active = False
    db.commit()
    return None
