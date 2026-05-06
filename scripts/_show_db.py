import sqlite3
from pathlib import Path

db_path = Path('reputa.db')
conn = sqlite3.connect(db_path)
cur = conn.cursor()

lines = []
lines.append(f"DB: {db_path.resolve()}")

def show_table(name, cols):
    lines.append(f"\n== {name} ==")
    cur.execute(f"SELECT {', '.join(cols)} FROM {name} ORDER BY id DESC LIMIT 5")
    for row in cur.fetchall():
        lines.append(str(row))

show_table('topics', ['id','name','main_keyword','negative_threshold','created_at'])
show_table('news_articles', ['id','topic_id','title','source','source_url','sentiment','sentiment_score','created_at'])
show_table('comments', ['id','news_article_id','source','username','comment_text','sentiment','sentiment_score','created_at'])

conn.close()

Path('D:/Reputa-Demo/scripts/_db_preview.txt').write_text('\n'.join(lines), encoding='utf-8')
