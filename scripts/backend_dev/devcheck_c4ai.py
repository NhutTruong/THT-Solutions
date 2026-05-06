import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.utils.crawl4ai_runner import crawl4ai_url

def test_crawl4ai_fb():
    url = "https://www.facebook.com/share/p/1FQuhv1grz/"
    try:
        data = crawl4ai_url(url)
        print("Data found: success. Markdown lines:", len(data.get("markdown", "").split("\n")))
        print(data.get("markdown", "")[:500])
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    test_crawl4ai_fb()
