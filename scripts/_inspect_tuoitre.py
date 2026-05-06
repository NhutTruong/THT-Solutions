import requests,re
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
print('len',len(html))
patterns=[
    r"comment[^\"\']{0,50}api[^\"\']{0,200}",
    r"object_id[^\"\']{0,50}\d{6,}",
    r"objectId[^\"\']{0,50}\d{6,}",
    r"comments?\.tuoitre[^\"\']{0,200}",
]
for pat in patterns:
    m=re.search(pat, html, re.I)
    print(pat, '->', (m.group(0)[:200] if m else None))
