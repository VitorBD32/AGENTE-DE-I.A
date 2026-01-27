from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text_from_blocks


def test_nlp_segments_from_layout():
    import pytest
    if not __import__('os').path.exists('tests/fixtures/layout_sample.pdf'):
        pytest.skip("layout sample fixture missing; skipping layout tests")

    doc = ingest_pdf_structured('tests/fixtures/layout_sample.pdf', extract_images=False)
    pages = doc['pages']
    sections = segment_text_from_blocks(pages)
    assert isinstance(sections, list)
    assert any('TÍTULO' in s['title'].upper() or 'Segunda' in s['title'] for s in sections)
