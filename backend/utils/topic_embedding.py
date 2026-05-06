"""
Embedding similarity cho relevance chủ đề (tùy chọn — cần sentence-transformers).

Chỉ load model khi TOPIC_RELEVANCE_EMBED_ENABLED=true trong Settings.
"""

from __future__ import annotations

import threading
from typing import Optional

import numpy as np

_model = None
_model_lock = threading.Lock()


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = np.linalg.norm(a)
    nb = np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def embedding_similarity(anchor: str, document: str) -> float | None:
    """Cosine similarity trong không gian embedding; None nếu tắt hoặc lỗi."""
    from backend.config import settings

    if not getattr(settings, "TOPIC_RELEVANCE_EMBED_ENABLED", False):
        return None
    a = (anchor or "").strip()
    b = (document or "").strip()
    if len(a) < 8 or len(b) < 12:
        return None
    global _model
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    mid = (settings.TOPIC_RELEVANCE_EMBED_MODEL or "").strip()
    if not mid:
        return None
    try:
        with _model_lock:
            if _model is None:
                _model = SentenceTransformer(mid)
            enc = _model.encode([a[:1800], b[:3800]], normalize_embeddings=True)
        return _cosine(enc[0], enc[1])
    except Exception:
        return None


def clear_cached_model() -> None:
    """Tiện ích test."""
    global _model
    with _model_lock:
        _model = None
