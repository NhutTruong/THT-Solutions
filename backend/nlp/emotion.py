from transformers import pipeline
from typing import Dict, Any

class EmotionDetector:
    def __init__(self, model_name: str = "joeddav/xlm-roberta-large-xnli"):
        """
        Using a zero-shot cross-lingual model as a fallback for Vietnamese emotion detection
        if a specific fine-tuned model is not provided.
        """
        self.classifier = pipeline("zero-shot-classification", model=model_name)
        self.emotion_classes = ["anger", "fear", "sadness", "joy", "surprise", "neutral"]

    def detect_emotion(self, text: str) -> Dict[str, Any]:
        """
        Predict emotion classes for the input text.
        """
        if not text:
            return {"label": "neutral", "score": 0.0}

        try:
            # We predict using zero-shot classification across emotion classes
            result = self.classifier(text, candidate_labels=self.emotion_classes)
            
            # Highest scored label
            top_label = result['labels'][0]
            top_score = result['scores'][0]
            
            return {
                "label": top_label,
                "score": top_score,
                "all_scores": dict(zip(result['labels'], result['scores']))
            }
        except Exception as e:
            print(f"Error classifying emotion: {e}")
            return {"label": "neutral", "score": 0.0, "error": str(e)}
