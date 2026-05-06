import requests,re
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/tuoitrenew.detail.22122025v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
for pat in ['_idSettings', 'domainId', 'appKey', 'comment']:
    if pat in js:
        print('has', pat)

m=re.search(r"_idSettings\s*=\s*\{[^}]+\}", js)
print('idsettings', bool(m))
if m:
    print(m.group(0)[:500])
