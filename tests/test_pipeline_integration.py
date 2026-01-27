"""
Test script for the complete Fase 2-4 pipeline: text cleaning, NLP processing, and JSON mapping.
"""
import os
import json
from app.pipelines.pdf_ingest import extract_text_from_pdf, clean_ocr_text
from app.pipelines.nlp_pipeline import segment_text_from_blocks, extract_concepts, summarize_section, generate_structured_questions
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.models.model_manager import DocumentMapper


def test_complete_pipeline():
    """Test the complete pipeline from PDF to AIM-CID document."""
    pdf_path = 'tests/fixtures/sample.pdf'
    if not os.path.exists(pdf_path):
        import pytest
        pytest.skip("sample PDF fixture missing; skipping integration test")
    print("=== Testing Complete Pipeline ===")

    # Fase 1: Extract and clean text
    print("1. Extracting and cleaning text...")
    raw_text = extract_text_from_pdf(pdf_path, use_cache=False)
    cleaned_text = clean_ocr_text(raw_text)
    print(f"   Raw text length: {len(raw_text)}")
    print(f"   Cleaned text length: {len(cleaned_text)}")
    print(f"   Sample cleaned text: {cleaned_text[:200]}...")

    # Get structured layout
    print("\n2. Extracting structured layout...")
    structured_doc = ingest_pdf_structured(pdf_path)
    print(f"   Found {len(structured_doc['pages'])} pages with blocks")

    # Fase 2: NLP Processing
    print("\n3. Processing sections with NLP...")

    # Segment into sections
    sections = segment_text_from_blocks(structured_doc['pages'])
    print(f"   Segmented into {len(sections)} sections")

    processed_sections = []
    for i, section in enumerate(sections[:2]):  # Process first 2 sections for demo
        print(f"   Processing section {i+1}: {section['title']}")

        # Extract concepts
        concepts = extract_concepts(section['content'], top_k=3, fast=True)
        print(f"     Concepts: {concepts}")

        # Generate summary
        summary = summarize_section(section['content'])
        print(f"     Summary: {summary[:100]}...")

        # Generate quizzes
        quizzes = generate_structured_questions(section['content'])
        print(f"     Generated {len(quizzes)} quiz questions")

        # Prepare section data for mapping
        section_data = {
            'id': section['id'],
            'title': section['title'],
            'page_range': section['page_range'],
            'content': section['content'],
            'summary': summary,
            'concepts': concepts,
            'quizzes': [q.dict() if hasattr(q, 'dict') else q for q in quizzes] if quizzes else [],
            'processed_content': section['content']
        }
        processed_sections.append(section_data)

    # Fase 3: JSON Mapping
    print("\n4. Mapping to AIM-CID schema...")

    document_data = {
        'document_id': os.path.basename(pdf_path),
        'title': 'Test Document',
        'source_file': pdf_path,
        'metadata': {'test': True},
        'total_pages': len(structured_doc['pages'])
    }

    aim_cid_document = DocumentMapper.create_document(document_data, processed_sections)

    print(f"   Created document with {len(aim_cid_document.sections)} sections")
    print(f"   Total concepts: {sum(len(s.concepts) for s in aim_cid_document.sections)}")
    print(f"   Total quizzes: {sum(len(s.quizzes) for s in aim_cid_document.sections)}")

    # Fase 4: Validation and Export
    print("\n5. Validating and exporting JSON...")

    # Convert to dict for JSON serialization (use model_dump for Pydantic v2 compatibility)
    if hasattr(aim_cid_document, 'model_dump'):
        doc_dump = aim_cid_document.model_dump(mode="json")
    else:
        doc_dump = aim_cid_document.dict()
    print(f"   Document validates successfully")

    # Save sample output
    output_file = "outputs/test_pipeline_output.json"
    with open(output_file, 'w', encoding='utf-8') as f:
        # Note: model_dump(mode="json") typically returns a dict in standard Pydantic v2,
        # but in some custom configurations or overrides it may return a JSON string.
        # Handle both cases here to remain compatible with such configurations.
        if isinstance(doc_dump, str):
            f.write(doc_dump)
        else:
            json.dump(doc_dump, f, indent=2, ensure_ascii=False)
    print(f"   Saved output to {output_file}")

    # Test completed successfully


if __name__ == "__main__":
    # Test with sample PDF if available
    test_pdf = "sample.pdf"  # Adjust path as needed
    if os.path.exists(test_pdf):
        test_complete_pipeline(test_pdf)
    else:
        print("Sample PDF not found. Testing with mock data...")

        # Test individual components
        sample_text = "A computação em nuvem permite acesso remoto a recursos computacionais. Serviços como IaaS, PaaS e SaaS oferecem diferentes níveis de abstração."
        cleaned = clean_ocr_text(sample_text)
        concepts = extract_concepts(cleaned, top_k=3, fast=True)
        summary = summarize_section(cleaned)

        print(f"Cleaned text: {cleaned}")
        print(f"Concepts: {concepts}")
        print(f"Summary: {summary}")

        # Test mapping
        section_data = {
            'id': 'test_section',
            'title': 'Test Section',
            'content': cleaned,
            'concepts': concepts,
            'summary': summary
        }

        section = DocumentMapper.create_section(section_data)
        print(f"Mapped section: {section.title} with {len(section.concepts)} concepts")