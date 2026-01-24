from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions, segment_text_from_blocks
from app.models.schema import Document, Section, MobileCard, Quiz

app = FastAPI(title="Agente IA - API")


@app.get("/")
def root():
    return RedirectResponse(url="/docs")

@app.post("/ingest")
async def ingest_pdf(file: UploadFile = File(...), structured: bool = False):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos PDF são suportados")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, file.filename)
        with open(tmp_path, "wb") as f:
            content = await file.read()
            f.write(content)

        if structured:
            doc_blocks = ingest_pdf_structured(tmp_path, extract_images=False)
            pages = doc_blocks.get('pages', [])
            sections_data = segment_text_from_blocks(pages)
        else:
            text = extract_text_from_pdf(tmp_path)
            sections_data = segment_text(text)

    sections = []
    for sec in sections_data:
        content = sec.get('content') if isinstance(sec, dict) else sec.get('content')
        summary = summarize_section(content)
        concepts = extract_concepts(content)
        raw_cards = generate_cards(concepts)
        mobile_cards = [MobileCard(title=rc.get('concept'), content=rc.get('card')) for rc in raw_cards]
        q_list = generate_structured_questions(content)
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

        page_range = sec.get('page_range') if isinstance(sec, dict) else ""
        if isinstance(page_range, list):
            page_range = f"{page_range[0]}-{page_range[-1]}"

        sections.append(Section(
            id=sec.get('id', 'sec'),
            title=sec.get('title', f"Seção {sec.get('id','')}") if isinstance(sec, dict) else sec.get('id', ''),
            page_range=page_range or "",
            summary=summary,
            concepts=concepts,
            mobile_cards=mobile_cards,
            quizzes=quizzes
        ))

    doc = Document(document_id="doc_api", title=file.filename, metadata={}, sections=sections)
    return JSONResponse(content=doc.dict())