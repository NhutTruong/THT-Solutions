import requests
article_id='20260123155335338'
app_key='lHLShlUMAshjvNkHmBzNqERFZammKUXB1DjEuXKfWAwkunzW6fFbfrhP/IG0Xwp7aPwhwIuucLW1TVC9lzmUoA=='
params={
    'pageindex':1,
    'pagesize':10,
    'objId':article_id,
    'objType':1,
    'sort':1,
    'appKey': app_key,
}
url='https://id.tuoitre.vn/api/getlist-comment.api'
resp=requests.get(url,params=params,headers={'User-Agent':'Mozilla/5.0'},timeout=15)
with open('D:\\Reputa-Demo\\scripts\\_tuoitre_resp.json','w',encoding='utf-8') as f:
    f.write(resp.text)
print('status', resp.status_code)
