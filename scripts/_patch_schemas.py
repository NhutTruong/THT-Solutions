from pathlib import Path

path = Path('backend/schemas.py')
text = path.read_text(encoding='utf-8')

if 'username:' not in text:
    text = text.replace(
        'class CommentOut(BaseModel):\n    news_article_id: int\n    source: str\n    article_url: str\n    comment_text: str\n    like_count: int\n    reply_count: int\n    created_at: Optional[datetime] = None\n    sentiment: str\n    sentiment_score: float\n\n\nclass CommentSummaryOut(BaseModel):\n    total_comments: int\n    sentiment_counts: dict[str, int]\n    negative_top: List[CommentOut]\n\n\nclass CrawlRunResponseOut(BaseModel):\n',
        'class CommentOut(BaseModel):\n    news_article_id: int\n    source: str\n    article_url: str\n    comment_text: str\n    username: Optional[str] = None\n    like_count: int\n    reply_count: int\n    created_at: Optional[datetime] = None\n    sentiment: str\n    sentiment_score: float\n\n\nclass CommentSummaryOut(BaseModel):\n    total_comments: int\n    sentiment_counts: dict[str, int]\n    negative_top: List[CommentOut]\n    items: List[CommentOut] = []\n    negative_ratio: float = 0.0\n    sensitive_hits: int = 0\n    alert_level: Optional[str] = None\n\n\nclass CrawlRunResponseOut(BaseModel):\n'
    )

path.write_text(text, encoding='utf-8')
print('updated schemas')
