import pytest
from app.pipelines.pdf_ingest import extract_text_from_pdf

def test_extract_text():
    # Teste com um PDF de exemplo
    text = extract_text_from_pdf("path/to/test.pdf")
    assert len(text) > 0