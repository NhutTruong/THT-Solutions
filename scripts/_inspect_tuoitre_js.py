import requests,re
js_url='https://static-tuoitre.tuoitre.vn/tuoitre/web_js/corecommentv2.plugin.10102024v1.min.js'
js=requests.get(js_url,headers={'User-Agent':'Mozilla/5.0'}).text
print('len',len(js))
for pat in [r'https?://[^"\']*comment[^"\']*', r'/api[^"\']*comment[^"\']*', r'object_id', r'objectId']:
    m=re.search(pat, js)
    print(pat, '->', (m.group(0)[:200] if m else None))
# print some urls
urls=re.findall(r"https?://[^\"'\s>]+", js)
comment_urls=[u for u in urls if 'comment' in u.lower()]
print('comment urls', len(comment_urls))
for u in comment_urls[:20]:
    print(u)
