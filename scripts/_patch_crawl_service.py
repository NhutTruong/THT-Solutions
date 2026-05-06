from pathlib import Path

path = Path('backend/services/crawl_service.py')
text = path.read_text(encoding='utf-8')

if 'username=' not in text:
    text = text.replace(
        '                    row = Comment(\n                        news_article_id=article.id,\n                        source=comment["source"],\n                        article_url=comment["article_url"],\n                        comment_text=comment["comment_text"],\n                        like_count=comment["like_count"],\n                        reply_count=comment["reply_count"],\n                        created_at=comment["created_at"],\n                        sentiment=comment["sentiment"],\n                        sentiment_score=comment["sentiment_score"],\n                        comment_hash=comment_hash,\n                    )\n',
        '                    row = Comment(\n                        news_article_id=article.id,\n                        source=comment["source"],\n                        article_url=comment["article_url"],\n                        comment_text=comment["comment_text"],\n                        username=comment.get("username"),\n                        like_count=comment["like_count"],\n                        reply_count=comment["reply_count"],\n                        created_at=comment["created_at"],\n                        sentiment=comment["sentiment"],\n                        sentiment_score=comment["sentiment_score"],\n                        comment_hash=comment_hash,\n                    )\n'
    )

path.write_text(text, encoding='utf-8')
print('updated crawl_service')
