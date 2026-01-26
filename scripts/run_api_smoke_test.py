import sys, os
sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.api import app

client = TestClient(app)
with open('tests/fixtures/sample.pdf', 'rb') as f:
    files = {'file': ('sample.pdf', f, 'application/pdf')}
    resp = client.post('/ingest?structured=false', files=files)
    print('structured=false ->', resp.status_code)
    if resp.status_code != 200:
        print('Response text (truncated):', resp.text[:1000])
    else:
        data = resp.json()
        print('sections:', len(data.get('sections', [])))

# Try structured=true
with open('tests/fixtures/sample.pdf', 'rb') as f:
    files = {'file': ('sample.pdf', f, 'application/pdf')}
    resp = client.post('/ingest?structured=true', files=files)
    print('structured=true ->', resp.status_code)
    if resp.status_code != 200:
        print('Response text (truncated):', resp.text[:1000])
    else:
        data = resp.json()
        print('sections:', len(data.get('sections', [])))