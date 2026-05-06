import requests
from bs4 import BeautifulSoup
import re

headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
try:
    resp = requests.get("https://dantri.com.vn", headers=headers)
    soup = BeautifulSoup(resp.text, 'html.parser')
    for a in soup.find_all('a', href=True):
        if re.search(r'-\d{10,}\.htm', a['href']):
            href = "https://dantri.com.vn" + a['href'] if a['href'].startswith('/') else a['href']
            print("Found article:", href)
            resp2 = requests.get(href, headers=headers)
            print("Article fetched, searching for comments API in text...")
            apis = re.findall(r'https?://[^"\'\s<>]+comment[^"\'\s<>]+', resp2.text)
            if apis:
                print("Found possible APIs:")
                for api in set(apis):
                   print(" -", api)
            break
except Exception as e:
    print(e)
