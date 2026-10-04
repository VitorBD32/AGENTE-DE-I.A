import logging
import os
from sqlalchemy.orm import Session
from app.db.database import SessionLocal
from app.db.models import Job, JobStatusEnum, Document
from app.core.processor import process_pdf_to_document

logger = logging.getLogger(__name__)

# Tentar inicializar Google Gemini para workers Celery (se configurado)
try:
    from app.api_key import init_gemini

    try:
        init_gemini()
    except Exception:
        logger.debug("init_gemini() falhou no worker, ignorando")
except Exception:
    # app.api_key pode não existir ou não estar configurado; seguir sem Gemini
    logger.debug("api_key module não disponível no worker")

try:
    from celery import Celery
    _HAS_CELERY = True
except ImportError:
    Celery = None
    _HAS_CELERY = False

if _HAS_CELERY:
    celery_app = Celery(
        "educom_ai",
        broker=os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0"),
        backend=os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    )

    @celery_app.task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 3, 'countdown': 60})
    def process_pdf_task(self, job_id: str):
        """Task assíncrona para processar PDF usando Celery com retry automático."""
        _execute_pdf_task(job_id)
else:
    celery_app = None

    class _DummyTask:
        @staticmethod
        def delay(job_id: str):
            logger.info(f"Celery não instalado. Executando tarefa {job_id} síncronamente.")
            _execute_pdf_task(job_id)

        def __call__(self, *args, **kwargs):
            job_id = kwargs.get("job_id") or (args[0] if len(args) == 1 else args[1] if len(args) > 1 else None)
            if job_id:
                _execute_pdf_task(job_id)

    process_pdf_task = _DummyTask()


def _execute_pdf_task(job_id: str):
    db: Session = SessionLocal()
    try:
        # Buscar job no BD
        job = db.query(Job).filter(Job.id == job_id).first()
        if not job:
            logger.error(f"Job {job_id} not found")
            return

        # Verificar se arquivo existe
        if not os.path.exists(job.path):
            raise FileNotFoundError(f"PDF file not found: {job.path}")

        # Atualizar status para running
        job.status = JobStatusEnum.RUNNING.value
        db.commit()

        # Processar PDF
        doc = process_pdf_to_document(
            pdf_path=job.path,
            structured=bool(job.structured),
            fast=bool(job.fast),
            grouped=False,
            no_llm=bool(job.no_llm),
            enable_rag=True,
        )

        # Salvar documento no BD
        db_doc = Document(
            job_id=job.id,
            document_id=doc.document_id,
            title=doc.title,
            source_file=doc.source_file,
            metadata=doc.metadata,
            content_json=doc.model_dump(mode="json"),
        )
        db.add(db_doc)

        # Atualizar job
        job.status = JobStatusEnum.DONE.value
        job.processing_metadata = doc.metadata
        job.result_url = f'/api/document/{db_doc.id}'

        db.commit()
        logger.info(f"Job {job_id} completed successfully")

        # Limpar arquivo temporário após processamento
        try:
            os.remove(job.path)
        except Exception as e:
            logger.warning(f"Failed to remove temp file {job.path}: {e}")

    except Exception as e:
        logger.exception(f"Error processing job {job_id}: {e}")
        job = db.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = JobStatusEnum.FAILED.value
            job.error = str(e)
            db.commit()
        raise  # Re-raise para retry do Celery
    finally:
        db.close()
