import sys
import os
import json
from pipelines.pdf_ingest import extract_text_from_pdf
from pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_questions
from models.schema import Document, Section, MobileCard, Quiz


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "ingest":
        print("Uso: python -m app.main ingest <pdf_path>")
        return
    
    pdf_path = sys.argv[2]
    text = extract_text_from_pdf(pdf_path)
    sections_data = segment_text(text)
    
    sections = []
    for sec in sections_data:
        summary = summarize_section(sec["content"])
        concepts = extract_concepts(sec["content"])
        # Crie cards a partir dos conceitos
        raw_cards = generate_cards(concepts)
        mobile_cards = []
        for rc in raw_cards:
            title = rc.get("concept")
            content = rc.get("card")
            mobile_cards.append(MobileCard(title=title, content=content))
        # Gere questões (guardamos o texto bruto em um Quiz placeholder)
        q_text = generate_questions(sec["content"])
        quizzes = [Quiz(question=q_text, type="generated", options=[], answer="", justification="")]

        sections.append(Section(
            id=sec["id"],
            title=f"Seção {sec['id']}",
            page_range="1-10",  # Placeholder
            summary=summary,
            concepts=concepts,
            mobile_cards=mobile_cards,
            quizzes=quizzes
        ))
    
    doc = Document(
        document_id="doc_001",
        title=os.path.basename(pdf_path),
        metadata={"source": pdf_path},
        sections=sections
    )

    os.makedirs("outputs", exist_ok=True)
    out_path = os.path.join("outputs", os.path.basename(pdf_path) + ".json")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc.json(indent=2, ensure_ascii=False))

    print(f"Documento processado salvo em: {out_path}")

if __name__ == "__main__":
    main()