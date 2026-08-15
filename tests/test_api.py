from fastapi.testclient import TestClient
from app.api import app
import io

client = TestClient(app)

AUTH_HEADERS = {"X-API-Key": "dev-secret-key"}

def test_ingest_non_pdf():
    resp = client.post('/ingest', files={'file': ('test.txt', b'not a pdf')}, headers=AUTH_HEADERS)
    assert resp.status_code == 400


def test_health():
    # Sanity: get root (not implemented) - test client works
    assert client is not None


def test_ingest_structured_pdf():
    # Use existing sample fixture (smoke test)
    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=true', files=files, headers=AUTH_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    # Expect sections and metadata
    assert 'sections' in data
    assert len(data['sections']) > 0


def test_ingest_plain_pdf():
    # Test non-structured ingestion path
    with open('tests/fixtures/sample.pdf', 'rb') as f:
        files = {'file': ('sample.pdf', f, 'application/pdf')}
        resp = client.post('/ingest?structured=false', files=files, headers=AUTH_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert 'sections' in data
    assert len(data['sections']) > 0


def test_api_audit_endpoint():
    payload = {
        "raw_text": "Mitocôndrias produzem ATP através de respiração celular.",
        "document": {
            "document_id": "doc_test_audit",
            "title": "Mitocondria Test",
            "metadata": {},
            "sections": [
                {
                    "id": "sec_0",
                    "title": "Bio Celular",
                    "summary": "Mitocôndrias geram energia ATP celular.",
                    "concepts": [{"id": "c_1", "name": "ATP"}],
                    "mobile_cards": [{"title": "ATP", "content": "Moeda energética da célula."}],
                    "quizzes": [
                        {
                            "question": "O que as mitocôndrias produzem?",
                            "type": "multiple_choice",
                            "options": ["A) ATP", "B) Lipídios", "C) RNA", "D) Glicose"],
                            "correct_answer": "A",
                            "justification": "Mitocôndrias produzem ATP através da respiração celular."
                        }
                    ],
                    "processed_content": "Mitocôndrias produzem ATP através de respiração celular."
                }
            ]
        }
    }
    resp = client.post('/api/audit', json=payload, headers=AUTH_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert "audit_status" in data
    assert "faithfulness_score" in data
    assert data["schema_valid"] is True

