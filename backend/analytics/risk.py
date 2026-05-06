from typing import Dict, Any

class RiskScorer:
    def __init__(self, w1: float = 0.5, w2: float = 0.3, w3: float = 0.2):
        self.w1 = w1 # Weight for negative ratio
        self.w2 = w2 # Weight for topic growth
        self.w3 = w3 # Weight for discussion volume
        
    def calculate_trend_score(self, current_volume: int, historical_average: float) -> float:
        if historical_average == 0:
            return 1.0 # default to 1x if no history
        return current_volume / historical_average

    def calculate_risk_score(self, negative_ratio: float, topic_growth: float, discussion_volume: float) -> float:
        """
        Calculates the public opinion risk score.
        Expected inputs normalized or scaled appropriately.
        """
        return (self.w1 * negative_ratio) + (self.w2 * topic_growth) + (self.w3 * discussion_volume)
        
    def get_risk_level(self, risk_score: float) -> str:
        """
        Map risk score to qualitative levels. 
        Thresholds are heuristic and should be tuned.
        Assuming score typically ranges between 0.0 and roughly 2.0 or 3.0+
        """
        if risk_score >= 2.0:
            return "CRITICAL"
        elif risk_score >= 1.2:
            return "HIGH"
        elif risk_score >= 0.6:
            return "MEDIUM"
        else:
            return "LOW"
