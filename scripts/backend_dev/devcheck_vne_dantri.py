import requests
import json

def test_vne():
    article_id = "4809633"
    url = f"https://usi-saas.vnexpress.net/index/get?objectid={article_id}&objecttype=1&siteid=1000000&limit=5"
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    data = resp.json()
    print("VNE ErrorCode:", data.get("error"))
    print("VNE Data Keys:", data.get("data", {}).keys() if isinstance(data.get("data"), dict) else "Not dict")
    
    # Check dantri too
    # Example dantri url: https://dantri.com.vn/the-gioi/nga-to-ukraine-dung-vu-khi-hoa-hoc-20230206123456789.htm
    # Let's search internet for how to crawl dantri comments if don't know the exact api, but let's test typical API first:
    url2 = f"https://dantri.com.vn/api/comments?doc_id={article_id}"
    resp2 = requests.get(url2, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    try:
        data2 = resp2.json()
        print("Dantri API Success")
    except:
        print("Dantri API Failed")

if __name__ == "__main__":
    test_vne()
