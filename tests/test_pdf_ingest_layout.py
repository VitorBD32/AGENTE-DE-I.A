import os
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured


def test_ingest_layout_detects_header_footer_and_headings():
    import pytest
    # If fixture is missing, skip (reportlab may not be installed)
    if not os.path.exists('tests/fixtures/layout_sample.pdf'):
        pytest.skip("layout sample fixture missing; skipping layout tests")

    doc = ingest_pdf_structured('tests/fixtures/layout_sample.pdf', extract_images=False)
    assert 'pages' in doc
    assert len(doc['pages']) >= 2

    # headers and footers detected
    assert 'detected_headers' in doc
    assert any('Universidade X' in h for h in doc['detected_headers'])
    assert 'detected_footers' in doc
    assert any('Page' in f for f in doc['detected_footers'])

    # headings present
    headings = []
    for p in doc['pages']:
        for b in p['blocks']:
            if b['type'] == 'heading':
                headings.append(b['text'])
    assert any('TÍTULO' in h.upper() for h in headings)
