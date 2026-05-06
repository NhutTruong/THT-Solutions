import requests,re
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
for pat in [r'domainId\s*[:=]\s*\"[^\"]+\"', r'appKey\s*[:=]\s*\"[^\"]+\"', r'comment', r'object_id', r'objectId']:
    m=re.search(pat, html)
    print(pat, '->', m.group(0) if m else None)
