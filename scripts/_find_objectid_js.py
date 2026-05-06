import requests,re
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/corecommentv2.plugin.10102024v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
for pat in ['object_id','objectId','newsid','appKey','comment_id']:
    idx=js.find(pat)
    print(pat, idx)
    if idx!=-1:
        print(js[idx-120:idx+200])
        break
