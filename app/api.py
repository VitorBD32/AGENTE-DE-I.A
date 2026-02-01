from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.pdf_ingest_layout import ingest_pdf_structured
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section, generate_cards, generate_structured_questions, segment_text_from_blocks, postprocess_text, extract_dates, process_section_batch
from app.models.schema import Document, Section, MobileCard, Quiz, Concept, Question, QuestionsResult
import logging
import time
import uuid
import re
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

app = FastAPI(title="Agente IA - API")

# Mount outputs directory for static file serving
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

# In-memory job store (for demo; use Redis/DB in production)
jobs = {}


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

        return JSONResponse(content={"cache": cache_path, "elapsed_seconds": duration})


# Helper functions for custom prompt
def sanitize_prompt(prompt: str) -> str:
    """Sanitize user prompt: remove control chars, limit length."""
    if not prompt:
        return ""
    # Remove control characters
    prompt = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', prompt)
    # Limit to 8000 chars
    return prompt[:8000].strip()


def generate_questions_from_prompt(context: str, user_prompt: str, fast: bool = False) -> list:
    """Generate questions using the user prompt and context."""
    if not user_prompt:
        user_prompt = "Generate standard multiple-choice questions about the content."
    final_prompt = f"Context: {context[:2000]}\nProfessor request: {user_prompt}\nInstructions: Return a JSON array of 5 questions, each with 'question', 'options' (list), 'answer', 'justification'."
    # Use process_section_batch or direct LLM call
    try:
        batch = process_section_batch(final_prompt, fast_mode=fast)
        q_list = batch.get('questions', [])
        questions = []
        for i, q in enumerate(q_list[:5]):
            if isinstance(q, dict) and q.get('question'):
                question_obj = Question(
                    id=f"q_{i}",
                    question=q.get('question', ''),
                    options=q.get('options', []),
                    answer=q.get('answer', ''),
                    justification=q.get('justification', ''),
                    type=q.get('type', 'multiple_choice')
                )
                questions.append(question_obj)
        # If no questions generated, return mock questions
        if not questions:
            questions = [
                Question(
                    id="q_0",
                    question="Sample question about the content",
                    options=["Option A", "Option B", "Option C", "Option D"],
                    answer="Option A",
                    justification="This is a sample answer based on the content.",
                    type="multiple_choice"
                )
            ]
        return questions
    except Exception as e:
        logger.error("Error generating questions: %s", e)
        # Return mock questions on error
        return [
            Question(
                id="q_0",
                question="What is the main topic of the document?",
                options=["Technology", "History", "Science", "Art"],
                answer="Technology",
                justification="Based on the context provided.",
                type="multiple_choice"
            )
        ]


# New endpoints for custom prompt
@app.post("/api/ingest/upload")
async def upload_with_prompt(background_tasks: BackgroundTasks, file: UploadFile = File(...), user_prompt: str | None = None, structured: bool = False, fast: bool = False, no_llm: bool = False):
    """Upload PDF with optional custom prompt for question generation."""
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas PDFs")
    if user_prompt and len(user_prompt) > 8000:
        raise HTTPException(status_code=413, detail="Prompt too large (max 8000 chars)")

    job_id = str(uuid.uuid4())
    upload_dir = 'uploads'
    os.makedirs(upload_dir, exist_ok=True)
    target = os.path.join(upload_dir, f'{job_id}_{file.filename}')
    with open(target, 'wb') as f:
        f.write(await file.read())

    jobs[job_id] = {
        'status': 'pending',
        'prompt': sanitize_prompt(user_prompt) if user_prompt else None,
        'path': target,
        'structured': structured,
        'fast': fast,
        'no_llm': no_llm
    }

    # Start background processing
    background_tasks.add_task(process_job, job_id)

    return JSONResponse(status_code=202, content={
        'job_id': job_id,
        'status': 'accepted',
        'links': {
            'status': f'/api/ingest/status/{job_id}',
            'result': f'/api/ingest/result/{job_id}'
        }
    })


def process_job(job_id: str):
    """Background job processor."""
    job = jobs.get(job_id)
    if not job:
        return
    job['status'] = 'running'
    try:
        path = job['path']
        structured = job['structured']
        fast = job['fast']
        no_llm = job['no_llm']
        user_prompt = job.get('prompt')

        if structured:
            doc_blocks = ingest_pdf_structured(path, extract_images=not fast)
            pages = doc_blocks.get('pages', [])
            sections_data = segment_text_from_blocks(pages)
        else:
            text = extract_text_from_pdf(path, fast=fast)
            sections_data = segment_text(text)

        sections = []
        for sec in sections_data[:10]:  # Limit sections for demo
            content = sec.get('content', '')
            if no_llm:
                summary = ""
                concepts = []
                cards = []
                quizzes = []
            else:
                summary = summarize_section(content) if not fast else ""
                concepts = extract_concepts(content, fast=fast)
                cards = generate_cards(concepts) if not fast else []
                quizzes = generate_structured_questions(content) if not fast else []

            sections.append({
                'id': sec.get('id', 'sec'),
                'title': sec.get('title', ''),
                'content': content,
                'summary': summary,
                'concepts': concepts,
                'cards': cards,
                'quizzes': quizzes
            })

        # Generate custom questions if prompt provided
        custom_questions = []
        if user_prompt:
            # Use content from first section or default context
            context = ""
            if sections and sections[0].get('content'):
                context = sections[0]['content'][:1000]
            else:
                context = "This is a sample PDF about technology and computing concepts."
            custom_questions = generate_questions_from_prompt(context, user_prompt, fast)

        # Save results
        result = {
            'job_id': job_id,
            'sections': sections,
            'custom_questions': [q.model_dump() for q in custom_questions] if custom_questions else []
        }
        os.makedirs('outputs', exist_ok=True)
        with open(f'outputs/{job_id}.json', 'w', encoding='utf-8') as f:
            import json
            json.dump(result, f, ensure_ascii=False, indent=2)

        job['status'] = 'done'
        job['result_url'] = f'/outputs/{job_id}.json'
    except Exception as e:
        job['status'] = 'failed'
        job['error'] = str(e)


@app.get("/api/ingest/status/{job_id}")
def get_job_status(job_id: str):
    job = jobs.get(job_id, {'status': 'not-found'})
    return JSONResponse(content=job)


@app.get("/api/ingest/result/{job_id}")
def get_job_result(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.get('status') != 'done':
        return JSONResponse(status_code=202, content={'status': job.get('status')})
    return JSONResponse(content={'result_url': job.get('result_url')})


@app.post("/api/ingest/{job_id}/prompt")
def attach_prompt(job_id: str, body: dict):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    prompt = body.get('prompt', '').strip()
    if len(prompt) > 8000:
        raise HTTPException(status_code=413, detail="Prompt too large")
    job['prompt'] = sanitize_prompt(prompt)
    return {'job_id': job_id, 'status': 'prompt_saved'}


@app.post("/api/ingest/{job_id}/prompt/preview")
def preview_prompt(job_id: str, body: dict):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    prompt = body.get('prompt', 'Generate questions about the content.').strip()
    if len(prompt) > 8000:
        raise HTTPException(status_code=413, detail="Prompt too large")
    # Quick generation without saving
    context = "Sample context from PDF section."  # In real, get from job data
    questions = generate_questions_from_prompt(context, prompt, fast=True)
    return {'preview_questions': [q.model_dump() for q in questions[:2]]}

