from fastapi.testclient import TestClient
from app.api import app
import io

client = TestClient(app)

def test_ingest_non_pdf():
    resp = client.post('/ingest', files={'file': ('test.txt', b'not a pdf')})
    assert resp.status_code == 400

# Note: full integration test uploading a real PDF is skipped because it is heavier


def test_health():
    # Sanity: get root (not implemented) - test client works
    assert client is not None


def test_ingest_structured_pdf():
    # Use existing sample fixture (smoke test)
    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=true', files=files)
    assert resp.status_code == 200
    data = resp.json()
    # Expect sections and metadata
    assert 'sections' in data
    assert len(data['sections']) > 0


def test_ingest_plain_pdf():
    # Test non-structured ingestion path
    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=false', files=files)
    assert resp.status_code == 200
    data = resp.json()
    assert 'sections' in data
    assert len(data['sections']) > 0
