import sys
import os
import re

def parse_fb(text_data):
    comments = []
    lines = text_data.split('\n')
    idx = 0
    in_comments_section = False
    
    while idx < len(lines):
        line = lines[idx].strip()
        
        # Start of comments usually marked by 'Most relevant' or 'All comments' or simply starts appearing after 'Comment' button
        # In crawl4ai markdown:
        # 104: Comment
        # 105: Most relevant
        if line in ["Most relevant", "All comments", "View all comments", "Top comments"]:
            in_comments_section = True
            idx += 1
            continue
            
        if not in_comments_section:
            if line.startswith("All reactions:") or "comments" in line.lower() and idx < len(lines)-5:
                # We are getting close
                pass
                
        # Heuristic to find user and comment:
        # User format 1: [Tên User](url)
        # User format 2: Tên User (without link, but next line is comment text)
        # Often after user there is a timestamp: * [18m](url) or similar
        
        # Let's check format: [User Name] (some url)
        # or User Name followed by text, and not an action button like "Like", "Reply", "Share"
        match_bracket = re.match(r'^\[([^\]]+)\]\(https://www\.facebook\.com[^\)]+\)$', line)
        if match_bracket and "comment_id=" in line:
            # It's a Facebook user link
            user_name = match_bracket.group(1)
            # the next non-empty, non-action line is probably the comment
            c_idx = idx + 1
            comment_text = ""
            while c_idx < len(lines) and c_idx < idx + 5:
                n_line = lines[c_idx].strip()
                if not n_line or n_line.startswith("* [") or n_line == "Top fan" or n_line.startswith("![]"):
                    c_idx += 1
                    continue
                if n_line in ["Like", "Reply", "Share", "View 1 reply", "View more replies", "Follow"]:
                    break
                comment_text = n_line
                break
            
            if comment_text and comment_text not in ["Like", "Reply", "Share"] and len(comment_text) > 1:
                comments.append({"user": user_name, "comment": comment_text})
                idx = c_idx
        idx += 1
    return comments

if __name__ == "__main__":
    with open("c4ai-fb.txt", "r", encoding="utf-8") as f:
        data = parse_fb(f.read())
        for c in data:
            print(f"{c['user']}: {c['comment']}")
