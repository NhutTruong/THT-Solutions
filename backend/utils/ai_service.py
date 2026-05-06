"""
AI Service for sentiment analysis
"""
import logging
import os
from typing import Optional, Tuple

from backend.config import settings

logger = logging.getLogger(__name__)

# Optional heavy deps (transformers/torch). If missing, we fallback to rule-based.
try:
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, AutoConfig  # type: ignore
    import torch  # type: ignore
    _HAS_ML_DEPS = True
except Exception as e:  # pragma: no cover
    _HAS_ML_DEPS = False
    AutoTokenizer = None  # type: ignore
    AutoModelForSequenceClassification = None  # type: ignore
    torch = None  # type: ignore
    logger.warning(
        "ML dependencies not available (transformers/torch). "
        "Sentiment analysis will use rule-based fallback. "
        f"Reason: {e}"
    )

# Global model cache
_sentiment_models = {}
_sentiment_tokenizers = {}


def _model_registry() -> dict:
    return {
        "phobert": settings.SENTIMENT_MODEL_PHOBERT,
        "xlmr": settings.SENTIMENT_MODEL_XLMR,
        "default": settings.SENTIMENT_MODEL,
    }


def _resolve_model_key(model_key: Optional[str]) -> str:
    if not model_key:
        return settings.SENTIMENT_MODEL_DEFAULT or "default"
    key = model_key.strip().lower()
    alias = {
        "pho": "phobert",
        "phobert-base": "phobert",
        "xlm-r": "xlmr",
        "xlmroberta": "xlmr",
        "xlm-roberta": "xlmr",
        "xlm-roberta-base": "xlmr",
    }
    key = alias.get(key, key)
    return key


def _build_label_config(num_labels: int):
    if num_labels == 2:
        return {"negative": 0, "positive": 1}, {0: "negative", 1: "positive"}
    return {"negative": 0, "neutral": 1, "positive": 2}, {0: "negative", 1: "neutral", 2: "positive"}


def _load_model_and_tokenizer(model_name: str, num_labels: Optional[int] = None):
    local_only = os.path.isdir(model_name)
    tokenizer = AutoTokenizer.from_pretrained(
        model_name,
        use_fast=False,
        local_files_only=local_only,
    )
    if num_labels is None:
        model = AutoModelForSequenceClassification.from_pretrained(
            model_name,
            local_files_only=local_only,
        )
    else:
        label2id, id2label = _build_label_config(num_labels)
        cfg = AutoConfig.from_pretrained(
            model_name,
            num_labels=num_labels,
            label2id=label2id,
            id2label=id2label,
            local_files_only=local_only,
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            model_name,
            config=cfg,
            local_files_only=local_only,
        )
    return model, tokenizer


def get_sentiment_model(model_key: Optional[str] = None) -> Tuple[Optional[object], Optional[object]]:
    """Load sentiment analysis model (lazy loading)"""
    global _sentiment_models, _sentiment_tokenizers
    
    if not _HAS_ML_DEPS:
        return None, None

    key = _resolve_model_key(model_key)
    registry = _model_registry()
    model_name = registry.get(key, key)  # allow custom path/name

    if key not in _sentiment_models:
        try:
            logger.info(f"Loading sentiment model [{key}]: {model_name}")
            model, tokenizer = _load_model_and_tokenizer(model_name)
            model.eval()
            if settings.DEVICE == "cuda" and torch and torch.cuda.is_available():
                model = model.to("cuda")
            _sentiment_models[key] = model
            _sentiment_tokenizers[key] = tokenizer
            logger.info(f"Sentiment model [{key}] loaded successfully")
        except Exception as e:
            message = str(e)
            # If config expects 3 labels but checkpoint has 2, retry with num_labels=2
            if "size mismatch" in message and "bias" in message:
                try:
                    logger.warning(
                        f"Retry loading model [{key}] with num_labels=2 due to head mismatch."
                    )
                    model, tokenizer = _load_model_and_tokenizer(model_name, num_labels=2)
                    model.eval()
                    if settings.DEVICE == "cuda" and torch and torch.cuda.is_available():
                        model = model.to("cuda")
                    _sentiment_models[key] = model
                    _sentiment_tokenizers[key] = tokenizer
                    logger.info(f"Sentiment model [{key}] loaded successfully (num_labels=2)")
                except Exception as inner:
                    logger.error(f"Error loading sentiment model [{key}]: {inner}")
                    return None, None
            else:
                logger.error(f"Error loading sentiment model [{key}]: {e}")
                return None, None
    
    return _sentiment_models.get(key), _sentiment_tokenizers.get(key)


def _preprocess_text(text: str) -> str:
    """
    Tiền xử lý tối giản để ổn định pipeline:
    - chuẩn hóa khoảng trắng
    - chuyển về chữ thường
    """
    if not text:
        return ""
    return " ".join(text.strip().lower().split())


def analyze_sentiment(text: str, model_key: Optional[str] = None) -> dict:
    """
    Analyze sentiment of text
    Pipeline:
    1) Tiền xử lý văn bản
    2) Dự đoán bằng mô hình (nếu có) hoặc rule-based
    3) Trả nhãn và độ tin cậy
    Returns: {
        "label": "positive" | "neutral" | "negative",
        "score": float (0.0 - 1.0)
    }
    """
    cleaned_text = _preprocess_text(text)
    if not cleaned_text:
        return {"label": "neutral", "score": 0.5}
    
    model, tokenizer = get_sentiment_model(model_key)
    
    if model is None or tokenizer is None:
        if settings.SENTIMENT_FALLBACK.strip().lower() == "rule":
            # Fallback: simple rule-based
            text_lower = cleaned_text
            positive_words = ["tốt", "tuyệt", "xuất sắc", "hài lòng", "thích", "yêu"]
            negative_words = ["xấu", "tệ", "kém", "thất vọng", "ghét", "không thích"]
            
            pos_count = sum(1 for word in positive_words if word in text_lower)
            neg_count = sum(1 for word in negative_words if word in text_lower)
            
            if pos_count > neg_count:
                return {"label": "positive", "score": 0.7}
            elif neg_count > pos_count:
                return {"label": "negative", "score": 0.7}
            else:
                return {"label": "neutral", "score": 0.5}
        raise RuntimeError("Sentiment model not available. Check model path or dependencies.")
    
    try:
        # Tokenize and predict
        inputs = tokenizer(
            cleaned_text,
            return_tensors="pt",
            truncation=True,
            max_length=settings.SENTIMENT_MAX_LENGTH,
            padding=True
        )
        
        if settings.DEVICE == "cuda" and torch and torch.cuda.is_available():
            inputs = {k: v.to("cuda") for k, v in inputs.items()}
        
        with torch.no_grad():  # type: ignore[attr-defined]
            outputs = model(**inputs)
            predictions = torch.nn.functional.softmax(outputs.logits, dim=-1)  # type: ignore[attr-defined]
        
        # Get label and score
        probs = predictions[0].detach().cpu().tolist()
        label_id = int(max(range(len(probs)), key=lambda i: probs[i]))
        score = probs[label_id]

        # Map label ID -> label name (prefer model.config.id2label to avoid mismatch)
        label = "neutral"
        num_labels = getattr(getattr(model, "config", None), "num_labels", None)
        id2label = getattr(getattr(model, "config", None), "id2label", None)
        if isinstance(id2label, dict):
            raw_label = None
            if label_id in id2label:
                raw_label = id2label[label_id]
            elif str(label_id) in id2label:
                raw_label = id2label[str(label_id)]
            if raw_label is not None:
                raw = str(raw_label).strip().lower()
                # common conventions across sentiment models
                if "neg" in raw or raw in {"0", "negative"}:
                    label = "negative"
                elif "pos" in raw or raw in {"2", "positive"}:
                    label = "positive"
                elif "neu" in raw or raw in {"1", "neutral"}:
                    label = "neutral"
                elif raw.startswith("label_") and raw.replace("label_", "").isdigit():
                    idx = int(raw.replace("label_", ""))
                    default_map = {0: "negative", 1: "neutral", 2: "positive"}
                    label = default_map.get(idx, "neutral")
                else:
                    # fallback: use raw label if it already matches our schema
                    if raw in {"negative", "neutral", "positive"}:
                        label = raw
        else:
            # Fallback: assume training label order negative=0, neutral=1, positive=2
            label_map = {0: "negative", 1: "neutral", 2: "positive"}
            label = label_map.get(label_id, "neutral")

        # Handle binary models (2 labels) -> map to neutral if low confidence
        if num_labels == 2:
            # Default binary mapping: 0=negative, 1=positive
            if label not in {"negative", "positive"}:
                label = "negative" if label_id == 0 else "positive"
            if score < settings.SENTIMENT_NEUTRAL_THRESHOLD:
                label = "neutral"
        elif num_labels == 3:
            # Soft neutralization if the model is uncertain (top-2 margin is small)
            sorted_probs = sorted(probs, reverse=True)
            if len(sorted_probs) >= 2:
                margin = sorted_probs[0] - sorted_probs[1]
                if margin < settings.SENTIMENT_NEUTRAL_MARGIN:
                    label = "neutral"

        # Optional rule override for common neutral phrases
        if settings.SENTIMENT_RULE_OVERRIDE:
            neutral_phrases = [
                "bình thường",
                "tạm ổn",
                "tạm được",
                "không có gì nổi bật",
                "ổn thôi",
                "chưa có ấn tượng",
            ]
            if label in {"positive", "negative"} and any(p in cleaned_text for p in neutral_phrases):
                label = "neutral"
        
        return {
            "label": label,
            "score": float(score)
        }
    except Exception as e:
        logger.error(f"Error in sentiment analysis: {e}")
        return {"label": "neutral", "score": 0.5}


async def analyze_sentiment_async(text: str, model_key: Optional[str] = None) -> dict:
    """
    Chạy analyze_sentiment trong thread pool — tránh chặn event loop FastAPI khi Torch inference (CPU/GPU đều đồng bộ trong Python).
    """
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(analyze_sentiment, text, model_key)
