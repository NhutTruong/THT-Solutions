"""
Sentiment Analysis API (No authentication required for demo)
"""
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Query, Body
from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from uuid import uuid4
import csv
import io
from datetime import datetime, timedelta

from backend.database import get_db
from backend.auth import get_current_active_user
from backend.models import NewsArticle, Topic, User, AnalysisHistory, UrlAnalysisHistory
from backend.schemas import (
    ProductAnalyzeRequest,
    BulkAnalyzeRequest,
    NewsArticleOut,
    AnalyzeResult,
    AnalysisRequest,
    AnalysisHistoryOut,
    AnalysisResultOut,
    AnalysisDashboardOut,
)
from backend.utils import ai_service as ai_service_mod
from backend.utils.ai_service import analyze_sentiment_async
from backend.config import settings, sentiment_local_checkpoint_status
from backend.services.ml_service import ml_service

router = APIRouter(prefix="/analyze", tags=["Analysis"])


class AnalysisHistoryBulkDelete(BaseModel):
    ids: List[int] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    text: str


class AnalyzeResponse(BaseModel):
    label: str  # positive, neutral, negative
    score: float  # 0.0 - 1.0
    sentiment: str  # Alias for label
    sentiment_score: float  # Alias for score


@router.get("/models")
async def list_available_models():
    """Danh sách model sentiment + đường dẫn đã resolve (checkpoint cục bộ / Hugging Face)."""
    return {
        "default": settings.SENTIMENT_MODEL_DEFAULT,
        "models": {
            "phobert": settings.SENTIMENT_MODEL_PHOBERT,
            "xlmr": settings.SENTIMENT_MODEL_XLMR,
        },
        "local_checkpoints": sentiment_local_checkpoint_status(),
        "ml_dependencies_ok": bool(getattr(ai_service_mod, "_HAS_ML_DEPS", False)),
    }


@router.post("", response_model=AnalyzeResponse)
async def analyze_sentiment_endpoint(
    request: AnalyzeRequest,
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """Phân tích sắc thái của văn bản (không cần authentication)"""
    if not request.text or len(request.text.strip()) == 0:
        raise HTTPException(status_code=400, detail="Văn bản không được để trống")
    
    try:
        result = await analyze_sentiment_async(request.text, model_key=model)
        return AnalyzeResponse(
            label=result["label"],
            score=result["score"],
            sentiment=result["label"],
            sentiment_score=result["score"]
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi phân tích: {str(e)}")


@router.post("/text", response_model=AnalyzeResponse)
async def analyze_sentiment_text(
    request: AnalyzeRequest,
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """Alias endpoint for sentiment analysis"""
    return await analyze_sentiment_endpoint(request, model)


def _combine_input_text(title: Optional[str], content: Optional[str], input_text: Optional[str] = None) -> str:
    if input_text and input_text.strip():
        return input_text.strip()
    if title and content:
        return f"{title}. {content}"
    return content or title or ""


@router.post("/record", response_model=AnalysisResultOut)
async def analyze_and_save(
    payload: AnalysisRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """Phân tích và lưu lịch sử theo user"""
    try:
        input_text = _combine_input_text(payload.title, payload.content, payload.input_text)
        if not input_text.strip():
            raise HTTPException(status_code=400, detail="Nội dung phân tích không được để trống")

        result = await analyze_sentiment_async(input_text, model_key=model)
        emotion = ml_service.detect_emotion(input_text[:512]) if input_text else {}
        history = AnalysisHistory(
            user_id=current_user.id,
            title=payload.title,
            content=payload.content,
            input_text=input_text,
            sentiment=result.get("label", "neutral"),
            sentiment_score=result.get("score", 0.5),
            emotion_label=emotion.get("label"),
        )
        db.add(history)
        db.commit()
        db.refresh(history)

        return AnalysisResultOut(
            sentiment=result.get("label", "neutral"),
            sentiment_score=result.get("score", 0.5),
            history=AnalysisHistoryOut.model_validate(history),
        )
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Lỗi khi phân tích: {str(e)}")


@router.post("/record/bulk", response_model=List[AnalysisResultOut])
async def analyze_and_save_bulk(
    payload: List[AnalysisRequest],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """Phân tích và lưu lịch sử hàng loạt"""
    if not payload:
        raise HTTPException(status_code=400, detail="Danh sách phân tích trống")
    try:
        histories = []
        results: List[AnalysisResultOut] = []
        for item in payload:
            input_text = _combine_input_text(item.title, item.content, item.input_text)
            if not input_text.strip():
                continue
            result = await analyze_sentiment_async(input_text, model_key=model)
            emotion = ml_service.detect_emotion(input_text[:512]) if input_text else {}
            history = AnalysisHistory(
                user_id=current_user.id,
                title=item.title,
                content=item.content,
                input_text=input_text,
                sentiment=result.get("label", "neutral"),
                sentiment_score=result.get("score", 0.5),
                emotion_label=emotion.get("label"),
            )
            histories.append(history)
            results.append(AnalysisResultOut(
                sentiment=result.get("label", "neutral"),
                sentiment_score=result.get("score", 0.5),
                history=None,
            ))

        if not histories:
            raise HTTPException(status_code=400, detail="Không có nội dung hợp lệ để lưu")

        db.add_all(histories)
        db.commit()
        for idx, history in enumerate(histories):
            db.refresh(history)
            results[idx].history = AnalysisHistoryOut.model_validate(history)

        return results
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Lỗi khi phân tích: {str(e)}")


@router.get("/history", response_model=List[AnalysisHistoryOut])
async def list_history(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    sentiment: Optional[str] = Query(None),
    q: Optional[str] = Query(None, description="Lọc theo tiêu đề hoặc nội dung nhập"),
    days: Optional[int] = Query(None, ge=1, le=365, description="Chỉ bản ghi trong N ngày gần đây"),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Danh sách lịch sử phân tích"""
    query = db.query(AnalysisHistory).filter(AnalysisHistory.user_id == current_user.id)
    if sentiment:
        query = query.filter(AnalysisHistory.sentiment == sentiment)
    if days is not None:
        start = datetime.utcnow() - timedelta(days=days)
        query = query.filter(AnalysisHistory.created_at >= start)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                AnalysisHistory.title.ilike(like),
                AnalysisHistory.input_text.ilike(like),
            )
        )
    items = query.order_by(AnalysisHistory.created_at.desc()).offset(offset).limit(limit).all()
    return [AnalysisHistoryOut.model_validate(item) for item in items]


@router.delete("/history/{history_id}")
async def delete_analysis_history_item(
    history_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    row = db.query(AnalysisHistory).filter(
        AnalysisHistory.id == history_id,
        AnalysisHistory.user_id == current_user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch sử phân tích văn bản")
    db.delete(row)
    db.commit()
    return {"ok": True, "deleted_id": history_id}


@router.delete("/history")
async def delete_analysis_history_bulk(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    delete_all: bool = Query(False),
    payload: Optional[AnalysisHistoryBulkDelete] = Body(None),
):
    """Xóa theo danh sách id hoặc delete_all."""
    base = db.query(AnalysisHistory).filter(AnalysisHistory.user_id == current_user.id)
    if delete_all:
        n_deleted = base.delete(synchronize_session=False)
        db.commit()
        return {"ok": True, "deleted": int(n_deleted or 0)}
    ids = list(dict.fromkeys((payload or AnalysisHistoryBulkDelete()).ids))
    if not ids:
        raise HTTPException(status_code=400, detail="Thiếu ids hoặc dùng delete_all=true để xóa tất cả.")
    deleted = base.filter(AnalysisHistory.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "deleted": int(deleted or 0), "requested_ids": ids}


@router.post("/history/roundup")
async def analysis_history_roundup(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    days: int = Query(7, ge=1, le=30),
):
    """
    Tóm tắt nhanh hoạt động phân tích văn bản + URL (Gemini nếu cấu hình; fallback thống kê thuần).
    """
    start = datetime.utcnow() - timedelta(days=days)
    text_rows = (
        db.query(AnalysisHistory)
        .filter(AnalysisHistory.user_id == current_user.id, AnalysisHistory.created_at >= start)
        .order_by(AnalysisHistory.created_at.desc())
        .limit(20)
        .all()
    )
    url_rows = (
        db.query(UrlAnalysisHistory)
        .filter(UrlAnalysisHistory.user_id == current_user.id, UrlAnalysisHistory.analyzed_at >= start)
        .order_by(UrlAnalysisHistory.analyzed_at.desc())
        .limit(20)
        .all()
    )
    n_t, n_u = len(text_rows), len(url_rows)
    if n_t == 0 and n_u == 0:
        return {
            "text": None,
            "ai_available": False,
            "fallback_text": f"Không có phân tích văn bản hay URL nào trong {days} ngày gần đây.",
            "ai_error_code": None,
            "ai_rate_limited": False,
            "next_retry_at_iso": None,
            "counts": {"text": 0, "url": 0, "days": days},
        }

    lines: list[str] = []
    for r in text_rows:
        tit = (r.title or r.input_text or "")[:120]
        lines.append(f"[Văn bản] {tit} — cảm xúc: {r.sentiment}")
    for r in url_rows:
        tit = (r.title or r.url or "")[:120]
        lines.append(f"[URL/{r.platform or '?'}] {tit} — cảm xúc: {r.sentiment or '-'} rủi ro: {r.risk_level or '-'}")

    fallback = (
        f"Trong {days} ngày: {n_t} lần phân tích văn bản, {n_u} lần phân tích URL. "
        f"(Bật Gemini để có đoạn tóm tắt diễn giải.)"
    )

    try:
        from backend.services.llm_service import gemini_generate_with_meta

        prompt = (
            "Bạn là trợ lý Reputa. Tóm tắt siêu ngắn (5-8 dòng, tiếng Việt) hoạt động phân tích dưới đây. "
            "Nêu mẫu cảm xúc (tích cực/tiêu cực) và 1-2 dòng hàm ý. Không bịa số nếu không thấy trong dữ liệu.\n\n"
            + "\n".join(lines[:35])
        )
        out, meta = gemini_generate_with_meta(prompt)
        if out and out.strip():
            return {
                "text": out.strip(),
                "ai_available": bool(meta.get("ai_available")),
                "fallback_text": fallback,
                "ai_error_code": meta.get("ai_error_code"),
                "ai_rate_limited": bool(meta.get("ai_rate_limited")),
                "next_retry_at_iso": meta.get("next_retry_at_iso"),
                "counts": {"text": n_t, "url": n_u, "days": days},
            }
    except Exception:
        pass

    return {
        "text": None,
        "ai_available": False,
        "fallback_text": fallback,
        "ai_error_code": None,
        "ai_rate_limited": False,
        "next_retry_at_iso": None,
        "counts": {"text": n_t, "url": n_u, "days": days},
    }


@router.get("/dashboard", response_model=AnalysisDashboardOut)
async def analysis_dashboard(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    days: int = Query(30, ge=1, le=365),
):
    """Tổng quan phân tích theo user"""
    start_date = datetime.utcnow() - timedelta(days=days)
    base_query = db.query(AnalysisHistory).filter(
        AnalysisHistory.user_id == current_user.id,
        AnalysisHistory.created_at >= start_date,
    )

    total = base_query.with_entities(func.count(AnalysisHistory.id)).scalar() or 0
    positive_count = base_query.filter(AnalysisHistory.sentiment == "positive").count()
    neutral_count = base_query.filter(AnalysisHistory.sentiment == "neutral").count()
    negative_count = base_query.filter(AnalysisHistory.sentiment == "negative").count()

    if total > 0:
        positive_percentage = (positive_count / total) * 100
        neutral_percentage = (neutral_count / total) * 100
        negative_percentage = (negative_count / total) * 100
    else:
        positive_percentage = neutral_percentage = negative_percentage = 0.0

    daily_stats = base_query.with_entities(
        func.date(AnalysisHistory.created_at).label('date'),
        func.count(AnalysisHistory.id).label('count')
    ).group_by(func.date(AnalysisHistory.created_at)).order_by('date').all()

    items_by_day = [
        {"date": date.isoformat() if isinstance(date, datetime) else str(date), "count": count}
        for date, count in daily_stats
    ]

    sentiment_daily = base_query.with_entities(
        func.date(AnalysisHistory.created_at).label("date"),
        AnalysisHistory.sentiment.label("sentiment"),
        func.count(AnalysisHistory.id).label("count"),
    ).group_by(func.date(AnalysisHistory.created_at), AnalysisHistory.sentiment).order_by('date').all()

    sentiment_map = {}
    for date, sentiment, count in sentiment_daily:
        key = date.isoformat() if isinstance(date, datetime) else str(date)
        if key not in sentiment_map:
            sentiment_map[key] = {"date": key, "positive": 0, "neutral": 0, "negative": 0}
        if sentiment in {"positive", "neutral", "negative"}:
            sentiment_map[key][sentiment] = count

    sentiment_by_day = list(sentiment_map.values())

    return AnalysisDashboardOut(
        total=total,
        positive_count=positive_count,
        neutral_count=neutral_count,
        negative_count=negative_count,
        positive_percentage=round(positive_percentage, 2),
        neutral_percentage=round(neutral_percentage, 2),
        negative_percentage=round(negative_percentage, 2),
        recent_days=days,
        items_by_day=items_by_day,
        sentiment_by_day=sentiment_by_day,
    )


def _get_topic(db: Session, topic_id: Optional[int], user_id: int) -> Optional[Topic]:
    if topic_id is None:
        return None
    return db.query(Topic).filter(Topic.id == topic_id, Topic.user_id == user_id).first()


def _persist_article(db: Session, topic: Optional[Topic], payload: ProductAnalyzeRequest, sentiment_data: dict) -> Optional[NewsArticle]:
    if topic is None:
        return None
    source_url = payload.source_url or f"manual://{uuid4()}"
    existing = db.query(NewsArticle).filter(NewsArticle.source_url == source_url).first()
    if existing:
        return existing

    article = NewsArticle(
        topic_id=topic.id,
        title=payload.title,
        content=payload.content,
        summary=payload.content[:280] if payload.content else None,
        source=payload.source or "product_manual",
        source_url=source_url,
        author=payload.author,
        published_date=payload.published_date,
        sentiment=sentiment_data.get("label", "neutral"),
        sentiment_score=sentiment_data.get("score", 0.5),
    )
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


@router.post("/product", response_model=AnalyzeResult)
async def analyze_product(
    payload: ProductAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """
    Phân tích sentiment cho đánh giá sản phẩm và lưu vào News theo topic.
    """
    topic = _get_topic(db, payload.topic_id, current_user.id)
    result = await analyze_sentiment_async(payload.content or payload.title, model_key=model)
    article = _persist_article(db, topic, payload, result)
    return AnalyzeResult(
        sentiment=result.get("label", "neutral"),
        sentiment_score=result.get("score", 0.5),
        saved=article is not None,
        article=NewsArticleOut.model_validate(article) if article else None
    )


@router.post("/bulk", response_model=List[AnalyzeResult])
async def analyze_bulk(
    payload: BulkAnalyzeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """
    Phân tích nhiều đánh giá (manual/import) và lưu vào News theo topic.
    """
    articles = []
    for item in payload.items:
        topic = _get_topic(db, item.topic_id, current_user.id)
        result = await analyze_sentiment_async(item.content or item.title, model_key=model)
        article = _persist_article(db, topic, item, result)
        articles.append(AnalyzeResult(
            sentiment=result.get("label", "neutral"),
            sentiment_score=result.get("score", 0.5),
            saved=article is not None,
            article=NewsArticleOut.model_validate(article) if article else None
        ))
    return articles


@router.post("/file", response_model=List[AnalyzeResult])
async def analyze_file(
    file: UploadFile = File(...),
    topic_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    model: Optional[str] = Query(None, description="phobert | xlmr | custom"),
):
    """
    Phân tích sentiment từ file CSV (các cột: title, content, source_url optional).
    Nếu topic_id có, sẽ lưu vào News; nếu không, chỉ trả kết quả.
    """
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ CSV")

    content = await file.read()
    text = content.decode("utf-8", errors="ignore")
    reader = csv.DictReader(io.StringIO(text))
    results: List[AnalyzeResult] = []
    topic = _get_topic(db, topic_id, current_user.id) if topic_id else None

    for row in reader:
        title = row.get("title") or ""
        body = row.get("content") or ""
        source_url = row.get("source_url") or ""
        if not title.strip() and not body.strip():
            continue
        payload = ProductAnalyzeRequest(
            title=title,
            content=body,
            source_url=source_url,
            topic_id=topic.id if topic else None,
            source="csv_import",
        )
        result = await analyze_sentiment_async(body or title, model_key=model)
        article = _persist_article(db, topic, payload, result)
        results.append(AnalyzeResult(
            sentiment=result.get("label", "neutral"),
            sentiment_score=result.get("score", 0.5),
            saved=article is not None,
            article=NewsArticleOut.model_validate(article) if article else None
        ))

    return results
