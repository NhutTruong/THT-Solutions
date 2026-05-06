import requests
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/corecommentv2.plugin.10102024v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
needle='/api/getlist-comment.api'
idx=js.find(needle)
with open('D:\\Reputa-Demo\\scripts\\_getlist_ctx.txt','w',encoding='utf-8') as f:
    f.write(js[idx-300:idx+600])
print('wrote')
