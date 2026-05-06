import requests,re
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/tuoitrenew.detail.22122025v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
m=re.search(r"appKey\s*[:=]\s*\"([^\"]+)\"", js)
print('appKey', m.group(1) if m else None)
