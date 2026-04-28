import pytest

from app.core import processor


def test_processor_plain_no_llm(monkeypatch):
    monkeypatch.setattr(processor, "extract_text_from_pdf", lambda *_args, **_kwargs: "Primeira seção\n\nSegunda seção")

    doc = processor.process_pdf_to_document(
        "dummy.pdf",
        structured=False,
        grouped=False,
        fast=True,
        no_llm=True,
    )

    assert doc.title == "dummy.pdf"
    assert isinstance(doc.sections, list)
    assert len(doc.sections) >= 1


def test_processor_grouped_path(monkeypatch):
    monkeypatch.setattr(processor, "extract_text_from_pdf", lambda *_args, **_kwargs: "Conteúdo de teste")
    monkeypatch.setattr(processor, "segment_text", lambda _text: [{"id": "sec_1", "title": "T", "content": "Conteúdo"}])
    monkeypatch.setattr(
        processor,
        "process_section_batch",
        lambda _content, fast_mode=False: {
            "summary": "Resumo curto",
            "concepts": ["Algoritmo"],
            "cards": [{"title": "Algoritmo", "body": "Passo a passo"}],
            "questions": [{"question": "Q1", "options": ["A", "B"], "answer": "A", "justification": "ok"}],
        },
    )

    doc = processor.process_pdf_to_document(
        "dummy.pdf",
        structured=False,
        grouped=True,
        fast=True,
        no_llm=False,
    )

    assert len(doc.sections) == 1
    assert doc.sections[0].summary
    assert len(doc.sections[0].concepts) == 1


def test_processor_structured_no_llm(monkeypatch):
    monkeypatch.setattr(
        processor,
        "ingest_pdf_structured",
        lambda *_args, **_kwargs: {
            "pages": [{"page_number": 1, "blocks": [{"text": "Capítulo 1", "type": "heading"}, {"text": "Conteúdo", "type": "paragraph"}]}]
        },
    )
    monkeypatch.setattr(
        processor,
        "segment_text_from_blocks",
        lambda _pages: [{"id": "sec_1", "title": "Capítulo 1", "content": "Conteúdo", "page_range": [1, 1]}],
    )

    doc = processor.process_pdf_to_document(
        "dummy.pdf",
        structured=True,
        grouped=False,
        fast=True,
        no_llm=True,
    )

    assert len(doc.sections) == 1
    assert doc.sections[0].title == "Capítulo 1"
    assert doc.sections[0].summary == ""
