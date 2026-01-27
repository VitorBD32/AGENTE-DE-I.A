from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions, segment_text_from_blocks, postprocess_text, extract_dates, process_section_batch
from app.models.schema import Document, Section, MobileCard, Quiz, Concept
import logging
import time

logger = logging.getLogger(__name__)

app = FastAPI(title="Agente IA - API")


@app.get("/")
def root():
    return RedirectResponse(url="/docs")

@app.post("/ingest")
async def ingest_pdf(file: UploadFile = File(...), structured: bool = False, grouped: bool = False, fast: bool = False):
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos PDF são suportados")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, file.filename)
        with open(tmp_path, "wb") as f:
            content = await file.read()
            f.write(content)

        # write checkpoint
        with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
            lf.write('file_saved\n')

        if structured:
            doc_blocks = ingest_pdf_structured(tmp_path, extract_images=False)
            with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
                lf.write(f'ingested_structured pages={len(doc_blocks.get("pages",[]))}\n')
            pages = doc_blocks.get('pages', [])
            sections_data = segment_text_from_blocks(pages)
            with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
                lf.write(f'sections_count={len(sections_data)}\n')
            if sections_data:
                with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
                    lf.write('first_section_preview=' + repr(sections_data[0])[:500] + '\n')
        else:
            # pass fast flag into extractor to skip OCR when requested
            text = extract_text_from_pdf(tmp_path, fast=fast)
            with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
                lf.write(f'extracted_text_len={len(text)}\n')
            sections_data = segment_text(text)
            with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
                lf.write(f'sections_count={len(sections_data)}\n')
        # Build sections from sections_data
        sections = []
        try:
            for sec in sections_data:
                section_text = sec.get('content') if isinstance(sec, dict) else sec.get('content')
                processed_content = postprocess_text(section_text)
                # If grouped prompts requested, get summary/concepts/cards/questions in one call
                if grouped:
                    batch = process_section_batch(section_text, fast_mode=fast)
                    summary = batch.get('summary', '')
                    concepts = batch.get('concepts', [])
                    raw_cards = batch.get('cards', [])
                    q_list = batch.get('questions', [])
                else:
                    summary = summarize_section(section_text)
                    concepts = extract_concepts(section_text, fast=fast)
                    # instantiate Concept models
                    q_list = generate_structured_questions(section_text) if not fast else []

                    raw_cards = generate_cards(concepts)

                # instantiate Concept models
                concepts_list = [Concept(id=f"concept_{i}", name=c) if not isinstance(c, dict) else c for i, c in enumerate(concepts)]

                mobile_cards = []
                for rc in raw_cards:
                    title = rc.get('concept', 'Conceito') or 'Conceito'
                    title = title.strip()
                    card_body = rc.get('card', f'Card sobre o conceito: {title}') or f'Card sobre o conceito: {title}'
                    card_body = card_body.strip()
                    if not card_body or card_body == '...':
                        card_body = f'Card sobre o conceito: {title}'
                    mobile_cards.append(MobileCard(title=title, content=card_body))
                quizzes = []
                for q in q_list:
                    if isinstance(q, dict) and 'question' in q:
                        question = q.get('question', '').strip() or 'Questão baseada no conteúdo do texto'
                        correct_answer = q.get('answer', '').strip() or 'Resposta baseada no conteúdo do texto'
                        quizzes.append(Quiz(
                            question=question,
                            type=q.get('type','generated'),
                            options=q.get('options',[]),
                            correct_answer=correct_answer,
                            justification=q.get('justification','')
                        ))
                    else:
                        quizzes.append(Quiz(
                            question=str(q).strip() or 'Questão baseada no conteúdo do texto',
                            type='generated',
                            options=[],
                            correct_answer='Resposta baseada no conteúdo do texto',
                            justification=''
                        ))

                page_range = sec.get('page_range') if isinstance(sec, dict) else None
                if isinstance(page_range, list):
                    try:
                        page_range = [int(page_range[0]), int(page_range[-1])]
                    except (ValueError, TypeError, IndexError):
                        page_range = None
                else:
                    page_range = None

                dates = extract_dates(section_text)

                sections.append(Section(
                    id=sec.get('id', 'sec'),
                    title=sec.get('title', f"Seção {sec.get('id','')}") if isinstance(sec, dict) else sec.get('id', ''),
                    page_range=page_range,
                    summary=summary,
                    concepts=concepts_list,
                    mobile_cards=mobile_cards,
                    quizzes=quizzes,
                    dates=dates,
                    processed_content=processed_content
                ))
        except Exception as e:
            logger.exception("Erro ao processar upload /ingest")
            return JSONResponse(status_code=500, content={"error": "processing_failed", "detail": str(e)})

        doc = Document(
            document_id=f"doc_{hash(file.filename) if file.filename else 'unknown'}", 
            title=file.filename or "Documento sem nome", 
            metadata={"source": "api_upload"}, 
            sections=sections
        )
        # Prefer model_dump(mode="json") (pydantic v2) to get JSON-serializable values (e.g., datetimes)
        if hasattr(doc, 'model_dump'):
            data = doc.model_dump(mode="json")
            logger.debug("Document model_dump type=%s len=%s", type(data), (len(str(data)) if data is not None else 0))
            # Defensive: if data is None (unexpected), return an error
            try:
                import json as _json
                _dump = _json.dumps(data)
                with open('outputs/debug_doc_dump.json', 'w', encoding='utf-8') as _f:
                    _f.write(_dump)
            except Exception as _e:
                # fallback: write str(data)
                with open('outputs/debug_doc_dump.txt', 'w', encoding='utf-8') as _f:
                    _f.write(str(data))
            if data is None:
                logger.error("Document model_dump returned None")
                return JSONResponse(status_code=500, content={"error":"empty_document_dump"})
            return JSONResponse(content=data)
        else:
            # fallback: ensure serializable with default=str
            import json as _json
            data = _json.loads(_json.dumps(doc.dict(), default=str))
            logger.debug("Document dict fallback type=%s len=%s", type(data), (len(str(data)) if data is not None else 0))
            if data is None:
                return JSONResponse(status_code=500, content={"error":"empty_document_dict"})
            return JSONResponse(content=data)
@app.post("/ingest/extract")
async def extract_only(file: UploadFile = File(...), fast: bool = False, use_cache: bool = False):
    """Endpoint para extrair texto do PDF rapidamente e retornar o caminho do cache e tempo de execução.

    - fast: pula OCR e extrações de imagem
    - use_cache: se True, permite retornar de cache quando disponível (padrão False para medir tempo real)
    """
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos PDF são suportados")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, file.filename)
        with open(tmp_path, "wb") as f:
            content = await file.read()
            f.write(content)

        start = time.time()
        cache_path = extract_text_from_pdf(tmp_path, use_cache=use_cache, fast=fast, return_cache_path=True)
        duration = time.time() - start

