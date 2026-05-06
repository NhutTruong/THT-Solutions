import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer
from typing import Dict, Any

class PhoBERTSentimentAnalyzer:
    def __init__(self, model_name: str = "vinai/phobert-base"):
        """
        Loads PhoBERT tokenizer and a sequence classification model.
        Note: In a true production system, you'd use a fine-tuned PhoBERT model
        for sentiment analysis (e.g. 'nlptown/bert-base-multilingual-uncased-sentiment' 
        or a specific Vietnamese custom model path).
        """
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        
        # We assume a fine-tuned model path or load base and infer architecture.
        # 3 classes: 0 - negative, 1 - neutral, 2 - positive
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            model_name, 
            num_labels=3
        ).to(self.device)
        self.model.eval()

        self.labels_map = {
            0: "NEGATIVE",
            1: "NEUTRAL",
            2: "POSITIVE"
        }

    def predict_sentiment(self, text: str) -> Dict[str, Any]:
        """
        Return sentiment classification (positive, neutral, negative)
        and confidence score.
        """
        if not text:
            return {"label": "NEUTRAL", "score": 0.0}

        inputs = self.tokenizer(text, return_tensors="pt", truncation=True, max_length=256, padding=True)
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = self.model(**inputs)
            logits = outputs.logits
            probs = torch.nn.functional.softmax(logits, dim=-1)[0]
            
            confidence, predicted_class_id = torch.max(probs, dim=0)
            
            label = self.labels_map.get(predicted_class_id.item(), "NEUTRAL")
            score = confidence.item()

        return {
            "label": label,
            "score": score
        }
