import sys
import os
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.services.crawl_service import _match_topic_relaxed, _extract_title
from backend.utils.text_processing import clean_article_text

def test_crawl_flow():
    with open("c4ai-fb.txt", "r", encoding="utf-8") as f:
        markdown = f.read()
    
    title = _extract_title(markdown, "fallback")
    print("Title:", title)
    
    content_text = clean_article_text(markdown)
    print("Content len:", len(content_text))
    print("Content preview:", content_text[:200])
    
    if not content_text:
        print("Content empty => skipped")

if __name__ == "__main__":
    test_crawl_flow()
