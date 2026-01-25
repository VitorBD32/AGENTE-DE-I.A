from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions, segment_text_from_blocks, postprocess_text, extract_dates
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
        processed_content = postprocess_text(content)
        summary = summarize_section(content)
        concepts = extract_concepts(content)
        concepts_list = [Concept(id=f"concept_{i}", name=c) for i, c in enumerate(concepts)]
        raw_cards = generate_cards(concepts)
        mobile_cards = []
        for rc in raw_cards:
            title = rc.get('concept', 'Conceito').strip()
            content = rc.get('card', 'Conteúdo do card').strip()
            if not title:
                title = 'Conceito'
            if not content or content == '...':
                content = f'Card sobre o conceito: {title}'
            mobile_cards.append(MobileCard(title=title, content=content))
        q_list = generate_structured_questions(content)
        quizzes = []
        for q in q_list:
            if isinstance(q, dict) and 'question' in q:
                question = q.get('question', '').strip()
                if not question:
                    question = 'Questão baseada no conteúdo do texto'
                correct_answer = q.get('answer', '').strip()
                if not correct_answer:
                    correct_answer = 'Resposta baseada no conteúdo do texto'
                quizzes.append(Quiz(
                    question=question,
                    type=q.get('type','generated'),
                    options=q.get('options',[]),
                    correct_answer=correct_answer,
                    justification=q.get('justification','')
                ))
            else:
                quizzes.append(Quiz(
                    question=str(q) if str(q).strip() else 'Questão baseada no conteúdo do texto', 
                    type='generated', 
                    options=[], 
                    correct_answer='Resposta baseada no conteúdo do texto', 
                    justification=''
                ))

        page_range = sec.get('page_range') if isinstance(sec, dict) else ""
        if isinstance(page_range, list):
            page_range = f"{page_range[0]}-{page_range[-1]}"

        dates = extract_dates(content)

        sections.append(Section(
            id=sec.get('id', 'sec'),
            title=sec.get('title', f"Seção {sec.get('id','')}") if isinstance(sec, dict) else sec.get('id', ''),
            page_range=page_range or "",
            summary=summary,
            concepts=concepts_list,
            mobile_cards=mobile_cards,
            quizzes=quizzes,
            dates=dates,
            processed_content=processed_content
        ))

    doc = Document(
        document_id=f"doc_{hash(file.filename) if file.filename else 'unknown'}", 
        title=file.filename or "Documento sem nome", 
        metadata={"source": "api_upload"}, 
        sections=sections
    )
    return JSONResponse(content=doc.dict())