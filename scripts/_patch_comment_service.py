from pathlib import Path

path = Path('backend/services/comment_service.py')
text = path.read_text(encoding='utf-8')

if '"username"' not in text:
    text = text.replace(
        '    like_count = raw.get("like_count") or raw.get("likes") or raw.get("like")\n    reply_count = raw.get("reply_count") or raw.get("reply") or raw.get("replyCount")\n    return {\n        "comment_text": text,\n        "created_at": created_at,\n        "like_count": int(like_count or 0),\n        "reply_count": int(reply_count or 0),\n    }\n',
        '    like_count = raw.get("like_count") or raw.get("likes") or raw.get("like")\n    reply_count = raw.get("reply_count") or raw.get("reply") or raw.get("replyCount")\n    username = (\n        raw.get("username")\n        or raw.get("user_name")\n        or raw.get("userName")\n        or raw.get("full_name")\n        or raw.get("fullName")\n        or raw.get("name")\n        or raw.get("user")\n        or raw.get("nickname")\n        or "áº¨n danh"\n    )\n    return {\n        "comment_text": text,\n        "created_at": created_at,\n        "like_count": int(like_count or 0),\n        "reply_count": int(reply_count or 0),\n        "username": str(username) if username else "áº¨n danh",\n    }\n'
    )

text = text.replace(
    '                        "comment_text": norm["comment_text"],\n',
    '                        "comment_text": norm["comment_text"],\n                        "username": norm.get("username", "áº¨n danh"),\n'
)

path.write_text(text, encoding='utf-8')
print('updated comment_service')
