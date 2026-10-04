from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, RedirectResponse
import tempfile
import os
import json
from typing import Optional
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
from fastapi import Depends
from sqlalchemy.orm import Session
from app.db.database import get_db, init_db
from app.db.models import Job, JobStatusEnum, Document
try:
    from app.tasks.tasks import process_pdf_task
except Exception:
    process_pdf_task = None

logger = logging.getLogger(__name__)

app = FastAPI(title="Agente IA - API")

# Mount outputs directory for static file serving
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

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
                enable_rag=True,
            )
        except Exception as e:
            logger.exception("Erro ao processar upload /ingest")
            return JSONResponse(status_code=500, content={"error": "processing_failed", "detail": str(e)})

        return JSONResponse(content=doc.model_dump(mode="json"))

@app.post("/ingest/pim")
@app.post("/educom/pim")
async def ingest_pdf_pim(file: UploadFile = File(...), domain_name: Optional[str] = None):
    """Endpoint principal EDUCOM-AI: Gera o arquivo JSON unificado em nível de PIM (Capítulo 3 do TCC)."""
    from app.pipelines.educom_rag_pipeline import EducomRAGPipeline
    safe_name = _validate_pdf_filename(file.filename)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = os.path.join(tmpdir, safe_name)
        await _save_upload_file(file, tmp_path)

        try:
            pipeline = EducomRAGPipeline()
            pim_doc = pipeline.run(
                pdf_path=tmp_path,
                domain_name=domain_name,
                structured_layout=True,
            )
            return JSONResponse(content=pim_doc.model_dump(mode="json"))
        except Exception as e:
            logger.exception("Erro ao processar /ingest/pim")
            return JSONResponse(status_code=500, content={"error": "pim_processing_failed", "detail": str(e)})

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

        return JSONResponse(content={
            "status": "extracted",
            "cache": cache_path,
            "cache_path": cache_path,
            "duration_seconds": duration,
            "elapsed_seconds": duration,
            "fast": fast,
        })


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
async def upload_with_prompt(
    file: UploadFile = File(...),
    user_prompt: str | None = None,
    structured: bool = False,
    fast: bool = False,
    no_llm: bool = False,
    db: Session = Depends(get_db),
):
    """Upload PDF com armazenamento em BD e processamento via Celery."""
    safe_name = _validate_pdf_filename(file.filename)
    if user_prompt and len(user_prompt) > 8000:
        raise HTTPException(status_code=413, detail="Prompt too large (max 8000 chars)")

    upload_dir = 'uploads'
    os.makedirs(upload_dir, exist_ok=True)
    job_id = str(uuid.uuid4())
    target_path = os.path.join(upload_dir, f'{job_id}_{safe_name}')
    await _save_upload_file(file, target_path)

    # Criar registro de job no BD
    job = Job(
        id=job_id,
        status=JobStatusEnum.PENDING.value,
        prompt=sanitize_prompt(user_prompt) if user_prompt else None,
        path=target_path,
        structured=int(structured),
        fast=int(fast),
        no_llm=int(no_llm),
    )
    db.add(job)
    db.commit()

    # Enviar para fila Celery
    process_pdf_task.delay(job_id)

    return JSONResponse(status_code=202, content={
        'job_id': job_id,
        'status': 'accepted',
        'links': {
            'status': f'/api/ingest/status/{job_id}',
            'result': f'/api/ingest/result/{job_id}'
        }
    })


@app.get("/api/ingest/status/{job_id}")
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    """Obtém status do job do BD."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JSONResponse(content=job.to_dict())


@app.get("/api/ingest/result/{job_id}")
def get_job_result(job_id: str, db: Session = Depends(get_db)):
    """Obtém resultado do job do BD."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != JobStatusEnum.DONE.value:
        return JSONResponse(status_code=202, content={'status': job.status})
    # Retornar documento
    doc = db.query(Document).filter(Document.job_id == job_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return JSONResponse(content={'result_url': job.result_url, 'document': doc.content_json})


@app.get("/api/document/{doc_id}")
def get_document(doc_id: str, db: Session = Depends(get_db)):
    """Obtém documento processado pelo ID."""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return JSONResponse(content=doc.content_json)


@app.post("/api/questions/rag")
def generate_questions_with_rag(
    request: dict,
    db: Session = Depends(get_db)
):
    """Gera questões usando RAG para contexto enriquecido."""
    section_text = request.get("section_text", "")
    doc_id = request.get("doc_id")
    use_rag = request.get("use_rag", True)

    if not section_text:
        raise HTTPException(status_code=400, detail="section_text is required")

    try:
        from app.pipelines.nlp_pipeline import generate_structured_questions_with_rag
        questions = generate_structured_questions_with_rag(
            section_text=section_text,
            doc_id=doc_id,
            use_rag=use_rag
        )
        # questions is a list of dicts
        return JSONResponse(content={"questions": questions})
    except Exception as e:
        logger.exception("Error generating RAG questions")
        raise HTTPException(status_code=500, detail=f"RAG generation failed: {str(e)}")


@app.post("/api/questions/semantic-search")
def semantic_search_questions(
    request: dict,
    db: Session = Depends(get_db)
):
    """
    Busca semântica cross-documento e gera questões com contexto enriquecido.

    Body:
        query: Consulta semântica do professor
        top_k: Número de chunks a recuperar (padrão 5)
        use_rag: Se True, usa contexto RAG na geração (padrão True)
        doc_id: Filtrar busca por documento específico (opcional)
    """
    query = request.get("query", "").strip()
    top_k = int(request.get("top_k", 5))
    use_rag = request.get("use_rag", True)
    doc_id_filter = request.get("doc_id")

    if not query:
        raise HTTPException(status_code=400, detail="query is required")
    if top_k < 1 or top_k > 20:
        raise HTTPException(status_code=400, detail="top_k must be between 1 and 20")

    try:
        from app.db.vector_store import get_vector_store
        vector_store = get_vector_store()

        # Buscar chunks semanticamente similares
        matches = vector_store.search(
            query=query,
            top_k=top_k,
            doc_id_filter=doc_id_filter,
            distance_threshold=0.2
        )

        if not matches:
            return JSONResponse(content={"matches": [], "questions": [], "message": "Nenhum contexto encontrado para a query."})

        # Construir contexto combinado dos matches
        combined_context = "\n\n".join(
            f"[Seção: {m['metadata'].get('section_title', 'Desconhecida')}]\n{m['text']}"
            for m in matches
        )

        # Gerar questões com o contexto encontrado
        from app.pipelines.nlp_pipeline import generate_structured_questions_with_rag
        questions = generate_structured_questions_with_rag(
            section_text=combined_context,
            doc_id=doc_id_filter,
            use_rag=False  # Contexto já foi recuperado acima
        )

        return JSONResponse(content={
            "query": query,
            "matches": matches,
            "questions": questions
        })
    except Exception as e:
        logger.exception("Error in semantic search")
        raise HTTPException(status_code=500, detail=f"Semantic search failed: {str(e)}")


@app.delete("/api/document/{doc_id}/rag")
def delete_document_from_rag(doc_id: str):
    """Remove todos os chunks de um documento do banco vetorizado."""
    try:
        from app.db.vector_store import get_vector_store
        vector_store = get_vector_store()
        vector_store.delete_document(doc_id)
        return JSONResponse(content={"message": f"Documento {doc_id} removido do índice RAG."})
    except Exception as e:
        logger.exception("Error deleting document from RAG")
        raise HTTPException(status_code=500, detail=f"RAG delete failed: {str(e)}")


# Inicializar BD na startup
@app.on_event("startup")
async def startup():
    init_db()
