import sys
import os
import json
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions, segment_text_from_blocks, process_section_batch
from app.models.schema import Document, Section, MobileCard, Quiz, Concept


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "ingest":
        print("Uso: python -m app.main ingest <pdf_path> [--structured] [--no-llm] [--fast] [--grouped]")
        return

    pdf_path = sys.argv[2]
    structured = "--structured" in sys.argv
    no_llm = "--no-llm" in sys.argv
    fast_mode = "--fast" in sys.argv
    grouped = "--grouped" in sys.argv  # force grouped prompt per section (fewer LLM calls)

    sections = []

    if structured:
        # use layout-aware ingestion
        doc_blocks = ingest_pdf_structured(pdf_path, extract_images=False)
        pages = doc_blocks.get('pages', [])
        sections_data = segment_text_from_blocks(pages)
    else:
        text = extract_text_from_pdf(pdf_path)
        sections_data = segment_text(text)
    
    # Limit sections in fast mode
    if fast_mode and len(sections_data) > 20:
        print(f"Fast mode: processing first 20 of {len(sections_data)} sections")
        sections_data = sections_data[:20]

    for sec in sections_data:
        content = sec.get('content') if isinstance(sec, dict) else sec.get('content')
        if no_llm:
            summary = ""
            concepts = []
            raw_cards = []
            q_list = []
        else:
            # If fast_mode prefer grouped prompt (fewer LLM calls)
            if grouped:
                batch = process_section_batch(content, fast_mode=fast_mode)
                summary = batch.get('summary', '')
                concepts = batch.get('concepts', [])
                raw_cards = batch.get('cards', [])
                q_list = batch.get('questions', [])
            elif fast_mode:
                batch = process_section_batch(content, fast_mode=True)
                summary = batch.get('summary', '')
                concepts = batch.get('concepts', [])
                raw_cards = batch.get('cards', [])
                q_list = batch.get('questions', [])
            else:
                summary = summarize_section(content)
                concepts = extract_concepts(content, fast=fast_mode)
                # Crie cards a partir dos conceitos
                raw_cards = generate_cards(concepts[:3] if fast_mode else concepts)  # limit cards in fast mode
                # Gere questões
                q_list = generate_structured_questions(content) if not fast_mode else []  # skip questions in fast mode

        mobile_cards = []
        for rc in raw_cards:
            title = None
            content_card = None
            if isinstance(rc, dict):
                title = rc.get("concept") or rc.get("title") or rc.get("name")
                content_card = rc.get("card") or rc.get("body") or rc.get("content")
            else:
                # fallback to string representation
                title = str(rc)
                content_card = str(rc)

            # ensure strings (pydantic will validate)
            if title is None:
                title = ""
            if content_card is None:
                content_card = ""

            mobile_cards.append(MobileCard(title=title, content=content_card))

        quizzes = []
        for q in q_list:
            if isinstance(q, dict) and 'question' in q:
                quizzes.append(Quiz(
                    question=q.get('question',''),
                    type=q.get('type','generated'),
                    options=q.get('options',[]),
                    answer=q.get('answer',''),
                    justification=q.get('justification','')
                ))
            else:
                quizzes.append(Quiz(question=str(q), type='generated', options=[], answer='', justification=''))

        # Normalize page_range to Optional[List[int]]
        page_range = sec.get('page_range') if isinstance(sec, dict) else None
        if isinstance(page_range, str):
            try:
                parts = page_range.split('-', 1)
                if len(parts) != 2:
                    raise ValueError(f"Invalid page_range format: {page_range!r}")
                start, end = map(int, parts)
                page_range = [start, end]
            except (ValueError, TypeError):
                page_range = None
        elif isinstance(page_range, list) and len(page_range) >= 2:
            # ensure ints
            page_range = [int(page_range[0]), int(page_range[-1])]
        else:
            page_range = None

        # Normalize concepts to List[Concept]
        concept_objs = []
        try:
            if not concepts:
                concept_objs = []
            else:
                for i, c in enumerate(concepts):
                    # if already a Concept-like dict or model, let pydantic handle it
                    if isinstance(c, dict):
                        if 'id' not in c:
                            c['id'] = f"c_{i}_{abs(hash(c.get('name', str(c))) )%10000}"
                        concept_objs.append(c)
                    elif hasattr(c, 'id') and hasattr(c, 'name'):
                        concept_objs.append(c)
                    else:
                        name = str(c)
                        cid = f"c_{i}_{abs(hash(name))%10000}"
                        concept_objs.append(Concept(id=cid, name=name))
        except Exception:
            concept_objs = []

        sections.append(Section(
            id=sec.get('id', 'sec'),
            title=sec.get('title', f"Seção {sec.get('id','')}") if isinstance(sec, dict) else sec.get('id', ''),
            page_range=page_range,
            summary=summary,
            concepts=concept_objs,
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
        # Use model_dump(mode="json") if available to avoid datetime serialization issues
        if hasattr(doc, 'model_dump'):
            payload = doc.model_dump(mode="json")
            if isinstance(payload, str):
                f.write(payload)
            else:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        else:
            json.dump(doc.dict(), f, ensure_ascii=False, indent=2)

    print(f"Documento processado salvo em: {out_path}")

if __name__ == "__main__":
    main()