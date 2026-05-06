import requests

def test_dantri_api():
    article_id = "20240905101010101"
    urls = [
        f"https://dantri.com.vn/api/comment/listByNews/{article_id}",
        f"https://dantri.com.vn/api/comments?news_id={article_id}",
        f"https://dantri.com.vn/api/comments?article_id={article_id}",
        f"https://dantri.com.vn/api/comment?news_id={article_id}",
        f"https://dantri.com.vn/api/comment?article_id={article_id}",
        f"https://dantri.com.vn/comments/{article_id}",
    ]
    for url in urls:
        print("Testing:", url)
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            print(resp.status_code)
            if resp.status_code == 200:
                print(resp.text[:200])
        except Exception as e:
            pass

if __name__ == "__main__":
    test_dantri_api()
