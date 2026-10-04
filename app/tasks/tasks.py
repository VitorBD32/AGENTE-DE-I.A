import logging
import os
from sqlalchemy.orm import Session
from app.db.database import SessionLocal
from app.db.models import Job, JobStatusEnum, Document
from app.core.processor import process_pdf_to_document

try:
    # pyrefly: ignore [missing-import]
    from celery import Celery
    celery_app = Celery(
        "educom_ai",
        broker=os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0"),
        backend=os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
    )
    task_decorator = celery_app.task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 3, 'countdown': 60})
except ImportError:
    celery_app = None
    def task_decorator(fn):
        return fn

logger = logging.getLogger(__name__)

@task_decorator
def process_pdf_task(self_or_job_id, job_id: str = None):
    """Task assíncrona para processar PDF usando Celery com retry automático."""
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
