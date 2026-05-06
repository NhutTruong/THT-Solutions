import requests
import json
import re

def scrape_dantri():
    url = "https://dantri.com.vn/xa-hoi/ha-noi-xem-xet-dieu-chinh-bang-gia-dat-sau-nhieu-tranh-cai-20240905101010101.htm"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, headers=headers)
    
    # search for comment api or anything containing 'comment' or 'api'
    matches = re.findall(r'/[a-zA-Z0-9\-_/]*comment[a-zA-Z0-9\-_/]*', resp.text)
    print("Possible paths:", set(matches))
    
    # Also look for data-component='Comment'
    # or similar keywords
    # dump a block of script containing 'comment'
    for line in resp.text.split('\n'):
        if 'comment' in line.lower() and 'api' in line.lower():
            print("Found line:", line.strip()[:200])

if __name__ == "__main__":
    scrape_dantri()
