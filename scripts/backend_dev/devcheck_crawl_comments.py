import sys
import os
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.services.comment_service import crawl_vnexpress_comments, _resolve_article_id
import traceback

def test_vnexpress():
    url = "https://vnexpress.net/putin-canh-bao-dap-tra-manh-me-neu-ukraine-dung-vu-khi-tam-xa-4809633.html"
    try:
        print("Article ID:", _resolve_article_id(url))
        comments = crawl_vnexpress_comments(url, limit=5)
        print("VNExpress comments:", comments)
    except Exception as e:
        traceback.print_exc()

if __name__ == "__main__":
    test_vnexpress()
