import datetime
import re
from typing import Any

from backend.utils.ai_service import analyze_sentiment
from backend.utils.text_processing import content_hash


def crawl_facebook_comments(markdown_data: str, article_url: str, limit: int = 50) -> list[dict[str, Any]]:
    comments = []
    lines = markdown_data.split('\n')
    idx = 0
    in_comments_section = False
    
    while idx < len(lines):
        line = lines[idx].strip()
        
        if line in ["Most relevant", "All comments", "View all comments", "Top comments"]:
            in_comments_section = True
            idx += 1
            continue
            
        # Optional: heuristic to detect comments via bracketed user links
        #   [User Name](https://www.facebook.com/...comment_id=...)
        match_bracket = re.match(r'^\[([^\]]+)\]\(https://www\.facebook\.com[^\)]+comment_id=.*?\)$', line)
        
        # Another pattern: just the username text, no url, before a comment
        # We can just rely on the bracketed link which Facebook mbasic/crawl4ai always outputs.
        if match_bracket:
            user_name = match_bracket.group(1).strip()
            # If user_name is empty or just a space, it was an image/avatar link
            if len(user_name) > 1 and user_name != " ":
                c_idx = idx + 1
                comment_text = ""
                while c_idx < len(lines) and c_idx < idx + 8:
                    n_line = lines[c_idx].strip()
                    if not n_line or n_line.startswith("* [") or n_line == "Top fan" or n_line.startswith("![]"):
                        c_idx += 1
                        continue
                    if n_line in ["Like", "Reply", "Share", "View 1 reply", "View more replies", "Follow", "All reactions:"]:
                        break
                    if re.match(r'^\[.*?\]\(.*?\)$', n_line): # another link
                        break
                    comment_text = n_line
                    break
                
                if comment_text and comment_text not in ["Like", "Reply", "Share"] and len(comment_text) > 1:
                    # check if already added to avoid duplicates if avatar and name both have same link
                    if not any(c["comment_text"] == comment_text for c in comments):
                        sentiment = analyze_sentiment(comment_text)
                        comments.append({
                            "source": "facebook",
                            "article_url": article_url,
                            "comment_text": comment_text,
                            "username": user_name,
                            "like_count": 0,
                            "reply_count": 0,
                            "created_at": None,
                            "sentiment": sentiment.get("label", "neutral"),
                            "sentiment_score": sentiment.get("score", 0.5),
                        })
                idx = c_idx
        idx += 1
        if len(comments) >= limit:
            break
            
    return comments
