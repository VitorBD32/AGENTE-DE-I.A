import requests
url='http://127.0.0.1:8001/ingest?structured=true&grouped=true&fast=true'
files={'file':('book.pdf', open(r'D:\CONCURSO\AMAZON AWS COMPUTAÇÃO EM NUVEM LIVRO.pdf','rb'),'application/pdf')}
r = requests.post(url, files=files)
print('status', r.status_code)
print('headers', r.headers)
print('len', len(r.text))
print('start', repr(r.text[:500]))
# save body to file
with open('outputs/last_ingest_response.json','w',encoding='utf-8') as f:
    f.write(r.text)
print('saved outputs/last_ingest_response.json')
