import re

def parse():
    with open('c4ai-fb.txt', 'r', encoding='utf-8') as f:
        lines = f.read().split('\n')
    
    comments = []
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        match_bracket = re.search(r'^\[([^\]]+)\]\(https://.*?\b(?:comment_id=|comment_tracking=).*?\)$', line)
        if match_bracket:
            user_name = match_bracket.group(1).strip()
            print("Found user match:", user_name)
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
                    if re.match(r'^\[.*?\]\(.*?\)$', n_line):
                        break
                    comment_text = n_line
                    break
                if comment_text and comment_text not in ["Like", "Reply", "Share"] and len(comment_text) > 1:
                    print(f"Comment: {comment_text}")
                    comments.append({"user": user_name, "comment": comment_text})
                idx = c_idx
        
        idx += 1
    print("Total comments:", len(comments))

parse()
