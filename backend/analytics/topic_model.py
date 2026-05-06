from bertopic import BERTopic
from typing import List, Dict, Any

class TopicDetector:
    def __init__(self, language="multilingual"):
        """
        Initialize BERTopic model. For Vietnamese, 'multilingual' embedding works reasonably well.
        """
        self.model = BERTopic(language=language, calculate_probabilities=True)

    def extract_topics(self, documents: List[str]) -> Dict[str, Any]:
        """
        Fit model and return clustered topics and their keywords.
        """
        if not documents or len(documents) < 5:
            return {"error": "Not enough documents to cluster (minimum 5)."}
        
        try:
            topics, probs = self.model.fit_transform(documents)
            topic_info = self.model.get_topic_info()
            
            # Map topics to readable dictionary
            extracted_topics = {}
            for i, row in topic_info.iterrows():
                topic_id = row['Topic']
                if topic_id == -1:
                    continue # outlier
                
                # Extract top 5 words
                keywords = [word for word, score in self.model.get_topic(topic_id)[:5]]
                extracted_topics[topic_id] = {
                    "name": row['Name'],
                    "count": row['Count'],
                    "keywords": keywords
                }
            
            return {
                "topics_assignment": topics,
                "probabilities": probs.tolist() if probs is not None else [],
                "topics": extracted_topics
            }
        except Exception as e:
            return {"error": str(e)}
