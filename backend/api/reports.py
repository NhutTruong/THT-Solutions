from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.auth import get_current_active_user
from backend.database import get_db
from backend.services.analysis_report_service import build_analysis_report
from backend.services.business_insight_service import build_business_insights

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/analysis")
async def analysis_report(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_active_user),
    limit_articles: int = Query(0, ge=0, le=5000),
    limit_comments: int = Query(0, ge=0, le=5000),
    top_keywords: int = Query(20, ge=5, le=100),
    top_negative: int = Query(5, ge=1, le=50),
    include_classification: bool = Query(False),
):
    report, classification_rows = build_analysis_report(
        db=db,
        limit_articles=limit_articles,
        limit_comments=limit_comments,
        top_keywords=top_keywords,
        top_negative=top_negative,
        include_classification=include_classification,
        user_id=current_user.id,
    )
    payload = {"report": report}
    if include_classification:
        payload["classification"] = classification_rows
    return payload


@router.get("/business-insights")
async def business_insights(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_active_user),
    topic_id: int = Query(..., ge=1),
    competitor_topic_id: int = Query(..., ge=1),
    days: int = Query(30, ge=1, le=365),
    top_pain_points: int = Query(5, ge=3, le=10),
):
    if topic_id == competitor_topic_id:
        raise HTTPException(status_code=400, detail="Hai topic phải khác nhau để benchmark")

    payload = build_business_insights(
        db=db,
        user_id=current_user.id,
        primary_topic_id=topic_id,
        competitor_topic_id=competitor_topic_id,
        days=days,
        top_pain_points=top_pain_points,
    )
    if payload.get("error"):
        raise HTTPException(status_code=404, detail=payload["error"])
    return payload
