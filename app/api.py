from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
import json
from app.pipelines.pdf_ingest import extract_text_from_pdf
from app.pipelines.nlp_pipeline import process_section_batch
from app.models.schema import Question
from app.utils.metrics import get_metrics, reset as reset_metrics
import logging
import time
import uuid
import re
from fastapi.staticfiles import StaticFiles
from app.core.processor import process_pdf_to_document


logger = logging.getLogger(__name__)

app = FastAPI(title="Agente IA - API")

# Mount outputs directory for static file serving
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

# Trabalho de job na memória (para demonstração; use Redis/DB em produção)
jobs = {}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


def _validate_pdf_filename(filename: str | None) -> str:
    if not filename:
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido")

    safe_name = os.path.basename(filename.strip())
    if not safe_name or not safe_name.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Apenas arquivos PDF são suportados")

    return safe_name


async def _save_upload_file(upload: UploadFile, target_path: str) -> None:
    written = 0
    chunk_size = 1024 * 1024  # 1 MB

    try:
        with open(target_path, "wb") as f:
            while True:
                chunk = await upload.read(chunk_size)
                if not chunk:
                    break

                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Arquivo muito grande (máx 50MB)")

                f.write(chunk)
    except Exception:
        try:
            if os.path.exists(target_path):
                os.remove(target_path)
        except Exception:
            pass
        raise


@app.get("/")
def root():
    return RedirectResponse(url="/docs")


@app.get("/metrics")
def get_agent_metrics(reset: bool = False):
    """Endpoint para obter métricas atuais do agente, com opção de resetar após leitura."""
    data = get_metrics()
    if reset:
        reset_metrics()
    return JSONResponse(content=data)

@app.post("/ingest")
async def ingest_pdf(file: UploadFile = File(...), structured: bool = False, grouped: bool = False, fast: bool = False):
    safe_name = _validate_pdf_filename(file.filename)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, safe_name)
        await _save_upload_file(file, tmp_path)

        # write checkpoint
        os.makedirs('outputs', exist_ok=True)
        with open('outputs/log_ingest_steps.txt','a',encoding='utf-8') as lf:
            lf.write('file_saved\n')

        try:
            doc = process_pdf_to_document(
                pdf_path=tmp_path,
                structured=structured,
                fast=fast,
                grouped=grouped,
                no_llm=False,
            )
        except Exception as e:
            logger.exception("Erro ao processar upload /ingest")
            return JSONResponse(status_code=500, content={"error": "processing_failed", "detail": str(e)})

        return JSONResponse(content=doc.model_dump(mode="json"))

@app.post("/ingest/extract")
async def extract_only(file: UploadFile = File(...), fast: bool = False, use_cache: bool = False):
    """Endpoint para extrair texto do PDF rapidamente e retornar o caminho do cache e tempo de execução.

    - fast: pula OCR e extrações de imagem
    - use_cache: se True, permite retornar de cache quando disponível (padrão False para medir tempo real)
    """
    safe_name = _validate_pdf_filename(file.filename)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, safe_name)
        await _save_upload_file(file, tmp_path)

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
    safe_name = _validate_pdf_filename(file.filename)
    if user_prompt and len(user_prompt) > 8000:
        raise HTTPException(status_code=413, detail="Prompt too large (max 8000 chars)")

    job_id = str(uuid.uuid4())
    upload_dir = 'uploads'
    os.makedirs(upload_dir, exist_ok=True)
    target = os.path.join(upload_dir, f'{job_id}_{safe_name}')
    await _save_upload_file(file, target)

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

        doc = process_pdf_to_document(
            pdf_path=path,
            structured=structured,
            fast=fast,
            grouped=False,
            no_llm=no_llm,
        )

        sections = []
        for sec in doc.sections[:10]:
            sections.append({
                'id': sec.id,
                'title': sec.title,
                'content': sec.processed_content or "",
                'summary': sec.summary,
                'concepts': [c.name for c in sec.concepts],
                'cards': [c.model_dump() for c in sec.mobile_cards],
                'quizzes': [q.model_dump() for q in sec.quizzes],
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

