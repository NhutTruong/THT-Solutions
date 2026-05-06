import requests
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/corecommentv2.plugin.10102024v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
idx=js.find('object_id')
with open('D:\\Reputa-Demo\\scripts\\_objectid_ctx.txt','w',encoding='utf-8') as f:
    f.write(js[idx-200:idx+400])
print('wrote')
