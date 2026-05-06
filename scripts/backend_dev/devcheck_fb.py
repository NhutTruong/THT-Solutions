import requests
from bs4 import BeautifulSoup
import re

def scrape_fb():
    url = "https://mbasic.facebook.com/share/p/1FQuhv1grz/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/100.0.4896.127 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    resp = requests.get(url, headers=headers)
    soup = BeautifulSoup(resp.text, 'html.parser')
    
    # mbasic comment blocks usually have id="ufi_..." or a div with comments
    # let's just print all text inside div that looks like a comment.
    comments = []
    # mbasic facebook comments are often inside <div><h3>username</h3><div>comment</div></div>
    for h3 in soup.find_all('h3'):
        parent = h3.parent
        comment_div = parent.find('div')
        if comment_div:
            comments.append({
                "user": h3.text.strip(),
                "comment": comment_div.text.strip()
            })
            
    print("Found comments count:", len(comments))
    for c in comments[:5]:
        print(f"{c['user']}: {c['comment']}")
        
if __name__ == "__main__":
    scrape_fb()
