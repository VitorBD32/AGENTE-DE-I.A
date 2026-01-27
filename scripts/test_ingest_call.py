import sys, os
sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.api import app
c = TestClient(app)
with open('tests/fixtures/sample.pdf','rb') as f:
    files = {'file': ('sample.pdf', f, 'application/pdf')}
    r = c.post('/ingest?structured=true&grouped=false&fast=true', files=files)
    print('status', r.status_code)
    print('len content', len(r.content))
    print('first200', repr(r.content[:200]))
    try:
        print('json keys', list(r.json().keys()))
    except Exception as e:
        print('json parse error', e)
