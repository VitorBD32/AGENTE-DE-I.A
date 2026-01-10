from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import tempfile
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions
from app.models.schema import Document, Section, MobileCard, Quiz

app = FastAPI(title="Agente IA - API")

@app.post("/ingest")
async def ingest_pdf(file: UploadFile = File(...)):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos PDF são suportados")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, file.filename)
        with open(tmp_path, "wb") as f:
            content = await file.read()
            f.write(content)
        text = extract_text_from_pdf(tmp_path)

    sections_data = segment_text(text)
    sections = []
    for sec in sections_data:
        summary = summarize_section(sec["content"])
        concepts = extract_concepts(sec["content"])
        raw_cards = generate_cards(concepts)
        mobile_cards = [MobileCard(title=rc.get('concept'), content=rc.get('card')) for rc in raw_cards]
        q_list = generate_structured_questions(sec["content"])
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

        sections.append(Section(
            id=sec["id"],
            title=f"Seção {sec['id']}",
            page_range="1-10",
            summary=summary,
            concepts=concepts,
            mobile_cards=mobile_cards,
            quizzes=quizzes
        ))

    doc = Document(document_id="doc_api", title=file.filename, metadata={}, sections=sections)
    return JSONResponse(content=doc.dict())