import requests,re
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
for m in re.finditer(r'corecomment[^\"\']*', html):
    print(m.group(0)[:200])
