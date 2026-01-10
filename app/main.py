import sys
from pipelines.pdf_ingest import extract_text_from_pdf
from pipelines.nlp_pipeline import segment_text, extract_concepts
from models.schema import Document, Section

def main():
    if len(sys.argv) < 3 or sys.argv[1] != "ingest":
        print("Uso: python -m app.main ingest <pdf_path>")
        return
    
    pdf_path = sys.argv[2]
    text = extract_text_from_pdf(pdf_path)
    sections_data = segment_text(text)
    
    sections = []
    for sec in sections_data:
        summary = "Resumo placeholder"  # Integre LLM aqui
        concepts = extract_concepts(sec["content"])
        sections.append(Section(
            id=sec["id"],
            title=f"Seção {sec['id']}",
            page_range="1-10",  # Placeholder
            summary=summary,
            concepts=concepts,
            mobile_cards=[],  # Placeholder
            quizzes=[]  # Placeholder
        ))
    
    doc = Document(
        document_id="doc_001",
        title="Documento Processado",
        metadata={"source": pdf_path},
        sections=sections
    )
    
    print(doc.json(indent=2))  # Saída JSON

if __name__ == "__main__":
    main()