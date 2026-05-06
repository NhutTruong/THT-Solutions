import sqlite3, json
conn = sqlite3.connect("reputa.db")
cur = conn.cursor()
cur.execute("""
SELECT username, comment_text, sentiment, sentiment_score, article_url
FROM comments
ORDER BY id DESC
LIMIT 50
""")
rows = [
    {
        "username": r[0],
        "comment_text": r[1],
        "sentiment": r[2],
        "sentiment_score": r[3],
        "article_url": r[4],
    }
    for r in cur.fetchall()
]
conn.close()
open("comments.json", "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=2))
