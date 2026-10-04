from fastapi.testclient import TestClient
from app.api import app
import os

client = TestClient(app)


def test_extract_only_endpoint_returns_cache_path():
    path = 'tests/fixtures/sample.pdf'
    assert os.path.exists(path), "fixture sample.pdf must exist"
    with open(path, 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest/extract?fast=true&use_cache=false', files=files, headers={'X-API-Key': 'dev-secret-key'})
        assert resp.status_code == 200
        data = resp.json()
        assert data.get('status') == 'extracted'
        assert 'cache_path' in data
        assert 'duration_seconds' in data
        assert data['fast'] is True
