import requests

def test_vne():
    article_id = "4809633"
    urls = [
        f"https://usi-saas.vnexpress.net/index/get?objectid={article_id}&site=1&limit=5&offset=0",
        f"https://usi-saas.vnexpress.net/index/get?objectid={article_id}&site=1000000&limit=5&offset=0",
        f"https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1000000&limit=5",
        f"https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1003159&limit=5",
    ]
    for url in urls:
        print("Testing:", url)
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            print(resp.status_code, resp.text[:200])
        except Exception as e:
            print("Error:", e)

if __name__ == "__main__":
    test_vne()
