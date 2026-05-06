import requests
url='https://tuoitre.vn/them-loat-hang-hang-khong-han-quoc-cam-dung-sac-du-phong-tren-may-bay-20260123155335338.htm'
html=requests.get(url,headers={'User-Agent':'Mozilla/5.0'}).text
idx=html.find('appSettings')
print('idx', idx)
print(html[idx-200:idx+200])
