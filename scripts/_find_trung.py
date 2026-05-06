import sqlite3
conn = sqlite3.connect("reputa.db")
cur = conn.cursor()
cur.execute("SELECT c.id, c.username, c.comment_text, c.sentiment, c.sentiment_score, a.source_url FROM comments c JOIN news_articles a ON a.id=c.news_article_id WHERE c.username LIKE '%Trung%' ORDER BY c.id DESC")
rows = cur.fetchall()
for r in rows:
    print(r)
conn.close()
