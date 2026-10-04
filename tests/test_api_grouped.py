from fastapi.testclient import TestClient
from app.api import app


def test_ingest_grouped_smoke():
    client = TestClient(app)
    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=false&grouped=true', files=files, headers={'X-API-Key': 'dev-secret-key'})
        assert resp.status_code == 200
        data = resp.json()
        assert 'sections' in data
        assert isinstance(data['sections'], list)

    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=true&grouped=true', files=files, headers={'X-API-Key': 'dev-secret-key'})
        assert resp.status_code == 200
        data = resp.json()
        assert 'sections' in data
