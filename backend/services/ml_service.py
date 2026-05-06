"""
ML Service – Unified wrapper cho Sentiment + Emotion Detection.
Sử dụng Lazy Loading: các mô hình chỉ được tải vào RAM khi có yêu cầu đầu tiên.
"""
from __future__ import annotations
import threading
from typing import Optional

# --------------------------------------------------
# EMOTION RULES MAP (không cần model, siêu nhanh)
# Sử dụng dictionary từ khóa để phân loại cảm xúc
# làm tầng dự phòng khi không có GPU/model lớn.
# --------------------------------------------------

_ANGER_KW    = {"tức","giận","phẫn nộ","bực","điên","khùng","tệ hại","thất vọng","phản đối","sai","vô trách nhiệm","tội phạm","bất công","lừa đảo","lợi dụng","tham nhũng"}
_FEAR_KW     = {"sợ","lo","hoảng","nguy hiểm","rủi ro","đe dọa","khủng hoảng","tai nạn","chết","bệnh","thiên tai","thảm họa"}
_SADNESS_KW  = {"buồn","đau","mất mát","tiếc","thương","khóc","cô đơn","tuyệt vọng","xót xa","thất bại","nghèo khổ"}
_JOY_KW      = {"vui","hạnh phúc","tuyệt vời","tốt","hay","thành công","xuất sắc","khen","mừng","phấn khởi","tự hào","hy vọng"}
_SURPRISE_KW = {"ngạc nhiên","bất ngờ","choáng","shock","không ngờ","kỳ lạ","lạ","thú vị","ấn tượng"}


def _rule_based_emotion(text: str) -> dict:
    """Fast, deterministic rule-based emotion detection from keywords."""
    t = text.lower()
    scores = {
        "anger":    sum(1 for kw in _ANGER_KW    if kw in t),
        "fear":     sum(1 for kw in _FEAR_KW     if kw in t),
        "sadness":  sum(1 for kw in _SADNESS_KW  if kw in t),
        "joy":      sum(1 for kw in _JOY_KW      if kw in t),
        "surprise": sum(1 for kw in _SURPRISE_KW if kw in t),
    }
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return {"label": "neutral", "score": 1.0}
    total = sum(scores.values()) or 1
    return {"label": best, "score": round(scores[best] / total, 3)}


# --------------------------------------------------
# RISK SCORING ENGINE
# --------------------------------------------------

class RiskScorer:
    W1 = 0.5   # negative_ratio weight
    W2 = 0.3   # topic_growth weight
    W3 = 0.2   # discussion_volume (normalised) weight

    def score(
        self,
        negative_ratio: float,
        topic_growth: float = 1.0,
        discussion_volume: int = 0,
        hist_avg: float = 50.0,
    ) -> tuple[float, str]:
        """Returns (risk_score, level)."""
        vol_norm = min((discussion_volume / max(hist_avg, 1)), 3.0)  # cap at 3×
        raw = self.W1 * negative_ratio + self.W2 * min(topic_growth, 3.0) + self.W3 * vol_norm
        if raw >= 2.0:   level = "CRITICAL"
        elif raw >= 1.2: level = "HIGH"
        elif raw >= 0.6: level = "MEDIUM"
        else:            level = "LOW"
        return round(raw, 3), level


# --------------------------------------------------
# SINGLETON ML SERVICE
# --------------------------------------------------

class MLService:
    """
    Lazy-loaded singleton. Heavy models (PhoBERT, XLM-R) are imported and
    instantiated only on first call to the relevant method.
    """
    _instance: Optional["MLService"] = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._sentiment_model = None
                inst._emotion_model   = None
                inst._risk_scorer     = RiskScorer()
                inst._model_lock      = threading.Lock()
                cls._instance = inst
        return cls._instance

    # ---- Sentiment ----

    def _load_sentiment(self):
        if self._sentiment_model is not None:
            return
        try:
            from transformers import pipeline
            import torch
            device = 0 if torch.cuda.is_available() else -1
            self._sentiment_model = pipeline(
                "text-classification",
                model="wonrax/phobert-base-vietnamese-sentiment",
                device=device,
                truncation=True,
                max_length=256,
            )
        except Exception as e:
            print(f"[MLService] Could not load PhoBERT sentiment – falling back to rule-based. Reason: {e}")
            self._sentiment_model = "rule_based"

    def analyze_sentiment(self, text: str) -> dict:
        """Returns {'label': 'positive'|'neutral'|'negative', 'score': float}."""
        if not text:
            return {"label": "neutral", "score": 0.5}
        with self._model_lock:
            self._load_sentiment()
        try:
            if self._sentiment_model == "rule_based":
                raise RuntimeError("fallback")
            result = self._sentiment_model(text[:512])[0]
            label_map = {"NEG": "negative", "NEU": "neutral", "POS": "positive",
                         "LABEL_0": "negative", "LABEL_1": "neutral", "LABEL_2": "positive"}
            label = label_map.get(result["label"].upper(), result["label"].lower())
            return {"label": label, "score": round(result["score"], 4)}
        except Exception:
            # Fast rule-based fallback
            return _rule_based_sentiment_fallback(text)

    # ---- Emotion ----

    def detect_emotion(self, text: str, use_model: bool = False) -> dict:
        """
        Returns {'label': emotion, 'score': float}.
        use_model=True will attempt XLM-R zero-shot (slow, GPU recommended).
        Default is the fast rule-based engine.
        """
        if not text:
            return {"label": "neutral", "score": 1.0}
        if not use_model:
            return _rule_based_emotion(text)
        # Optional: XLM-R zero-shot
        with self._model_lock:
            if self._emotion_model is None:
                try:
                    from transformers import pipeline
                    import torch
                    device = 0 if torch.cuda.is_available() else -1
                    self._emotion_model = pipeline(
                        "zero-shot-classification",
                        model="joeddav/xlm-roberta-large-xnli",
                        device=device,
                    )
                except Exception as e:
                    print(f"[MLService] Emotion model load failed: {e}")
                    self._emotion_model = "rule_based"
        if self._emotion_model == "rule_based":
            return _rule_based_emotion(text)
        try:
            labels = ["anger", "fear", "sadness", "joy", "surprise", "neutral"]
            res = self._emotion_model(text[:512], candidate_labels=labels)
            return {"label": res["labels"][0], "score": round(res["scores"][0], 4)}
        except Exception:
            return _rule_based_emotion(text)

    # ---- Risk Scoring ----

    def calculate_risk(
        self,
        negative_count: int,
        total_count: int,
        discussion_volume: int = 0,
        topic_growth: float = 1.0,
        hist_avg: float = 50.0,
    ) -> tuple[float, str]:
        neg_ratio = negative_count / max(total_count, 1)
        return self._risk_scorer.score(neg_ratio, topic_growth, discussion_volume, hist_avg)


def _rule_based_sentiment_fallback(text: str) -> dict:
    t = text.lower()
    pos = sum(1 for w in _JOY_KW if w in t)
    neg = sum(1 for w in (_ANGER_KW | _SADNESS_KW | _FEAR_KW) if w in t)
    if pos > neg:
        return {"label": "positive", "score": round(pos / (pos + neg + 1), 3)}
    if neg > pos:
        return {"label": "negative", "score": round(neg / (pos + neg + 1), 3)}
    return {"label": "neutral", "score": 0.5}


# Public singleton
ml_service = MLService()
