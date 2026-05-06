import requests,re
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
urls=re.findall(r"https?://[^\"'\s>]+\.js", html)
print('js count', len(urls))
found=[]
for js_url in urls:
    try:
        js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'},timeout=15).text
    except Exception:
        continue
    if '_idSettings' in js or 'domainId' in js and 'appKey' in js:
        found.append(js_url)
print('found', len(found))
for u in found:
    print(u)
