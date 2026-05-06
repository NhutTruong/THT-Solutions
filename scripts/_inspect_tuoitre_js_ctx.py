import requests
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/corecommentv2.plugin.10102024v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
needle='/api/getlist-comment.api'
idx=js.find(needle)
print('idx', idx)
print(js[idx-200:idx+200])
