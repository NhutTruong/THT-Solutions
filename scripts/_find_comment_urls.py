import requests,re
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
urls=re.findall(r"https?://[^\"'\s>]+", html)
comment_urls=[u for u in urls if 'comment' in u.lower()]
print('comment urls', len(comment_urls))
for u in comment_urls[:20]:
    print(u)
