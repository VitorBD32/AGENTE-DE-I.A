# Persistência de Dados com PostgreSQL

## 1. Visão Geral

Atualmente, o projeto armazena dados de jobs em um dicionário Python em memória (`jobs = {}`). Isso significa que:
- **Problema**: Se o servidor reiniciar, todos os dados de processamento de PDFs são perdidos
- **Solução**: Implementar um banco de dados PostgreSQL para persistência durável

Este guia mostra como migrar de armazenamento em memória para PostgreSQL, mantendo a compatibilidade com a arquitetura EDUCOM.ML.

## 2. Arquitetura Proposta

```
┌─────────────────────────────────────────────────────────────┐
│                      FastAPI Server                         │
├─────────────────────────────────────────────────────────────┤
│  app/api.py (endpoints REST)                                │
│  app/core/processor.py (processamento)                      │
│  app/db/models.py (ORM com SQLAlchemy)                      │
└─────────────────────────────────────────────────────────────┘
                          ▼
┌─────────────────────────────────────────────────────────────┐
│              PostgreSQL (DBeaver)                           │
├─────────────────────────────────────────────────────────────┤
│  Tables: jobs, documents, sections, concepts, quizzes      │
│  - job_id (UUID)                                            │
│  - status (pending, running, done, failed)                 │
│  - document_metadata (JSONB)                                │
│  - token_usage (JSONB) ← para rastrear eficiência           │
│  - created_at, updated_at (timestamps)                      │
└─────────────────────────────────────────────────────────────┘
```

## 3. Instalação e Configuração

### 3.1 Instalar Dependências

```bash
# No seu venv, execute:
pip install sqlalchemy psycopg2-binary alembic
```

### 3.2 Criar Banco de Dados no PostgreSQL

Abra o DBeaver e execute:

```sql
-- Criar banco de dados
CREATE DATABASE educom_ai_db;

-- Criar usuário (opcional, mas recomendado)
CREATE USER educom_user WITH PASSWORD 'sua_senha_segura';
GRANT ALL PRIVILEGES ON DATABASE educom_ai_db TO educom_user;
```

### 3.3 Atualizar `.env`

Adicione as credenciais do banco:

```env
# .env
DATABASE_URL=postgresql://educom_user:sua_senha_segura@localhost:5432/educom_ai_db
SQLALCHEMY_ECHO=false  # mude para true para debug de queries SQL
```

## 4. Modelos ORM (SQLAlchemy)

Crie o arquivo `app/db/models.py`:

```python
from datetime import datetime
from sqlalchemy import Column, String, DateTime, JSON, Enum, ForeignKey, Integer
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
import enum
import uuid

Base = declarative_base()

class JobStatusEnum(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"

class Job(Base):
    """Modelo para armazenar jobs de processamento de PDF."""
    __tablename__ = "jobs"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    status = Column(String, default=JobStatusEnum.PENDING.value)
    prompt = Column(String, nullable=True)
    path = Column(String, nullable=False)
    structured = Column(Integer, default=0)  # 0=false, 1=true
    fast = Column(Integer, default=0)
    no_llm = Column(Integer, default=0)
    result_url = Column(String, nullable=True)
    error = Column(String, nullable=True)
    
    # Metadados do processamento
    processing_metadata = Column(JSON, nullable=True)  # {token_usage, timing, backend, etc}
    
    # Rastreamento temporal
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relacionamento com documentos
    documents = relationship("Document", back_populates="job")
    
    def to_dict(self):
        return {
            "job_id": self.id,
            "status": self.status,
            "prompt": self.prompt,
            "path": self.path,
            "result_url": self.result_url,
            "error": self.error,
            "processing_metadata": self.processing_metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

class Document(Base):
    """Modelo para armazenar documentos processados."""
    __tablename__ = "documents"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String, ForeignKey("jobs.id"), nullable=True)
    document_id = Column(String, unique=True)
    title = Column(String)
    source_file = Column(String, nullable=True)
    processing_date = Column(DateTime, default=datetime.utcnow)
    
    # Metadados estruturados
    metadata = Column(JSON, nullable=True)  # {structured, fast, grouped, no_llm, token_usage}
    
    # Resultado em JSON (serializado)
    content_json = Column(JSON, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relacionamentos
    job = relationship("Job", back_populates="documents")
    sections = relationship("Section", back_populates="document")

class Section(Base):
    """Modelo para seções de documentos."""
    __tablename__ = "sections"
    
    id = Column(String, primary_key=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    title = Column(String)
    page_range = Column(JSON, nullable=True)  # [start, end]
    summary = Column(String, nullable=True)
    processed_content = Column(String, nullable=True)
    
    document = relationship("Document", back_populates="sections")
    concepts = relationship("Concept", back_populates="section")
    quizzes = relationship("Quiz", back_populates="section")
    cards = relationship("MobileCard", back_populates="section")

class Concept(Base):
    """Modelo para conceitos extraídos."""
    __tablename__ = "concepts"
    
    id = Column(String, primary_key=True)
    section_id = Column(String, ForeignKey("sections.id"), nullable=False)
    name = Column(String)
    embedding = Column(JSON, nullable=True)  # vetor para RAG
    
    section = relationship("Section", back_populates="concepts")

class Quiz(Base):
    """Modelo para quizzes/questões."""
    __tablename__ = "quizzes"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    section_id = Column(String, ForeignKey("sections.id"), nullable=False)
    question = Column(String)
    type = Column(String, default="multiple_choice")
    options = Column(JSON)  # ["A) ...", "B) ..."...]
    correct_answer = Column(String)
    justification = Column(String)
    
    section = relationship("Section", back_populates="quizzes")

class MobileCard(Base):
    """Modelo para cards móveis."""
    __tablename__ = "mobile_cards"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    section_id = Column(String, ForeignKey("sections.id"), nullable=False)
    title = Column(String)
    content = Column(String)
    
    section = relationship("Section", back_populates="cards")
```

## 5. Gerenciador de Banco de Dados

Crie `app/db/database.py`:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
import os
from app.db.models import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./educom_ai.db")

engine = create_engine(
    DATABASE_URL,
    echo=os.getenv("SQLALCHEMY_ECHO", "false").lower() == "true",
    pool_pre_ping=True,  # verifica conexão antes de usar
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db() -> Session:
    """Dependency para FastAPI obter sessão."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """Cria todas as tabelas."""
    Base.metadata.create_all(bind=engine)

def drop_db():
    """Limpa todas as tabelas (apenas para teste)."""
    Base.metadata.drop_all(bind=engine)
```

## 6. Integração com FastAPI

Atualize `app/api.py` para usar o banco:

```python
from fastapi import Depends
from sqlalchemy.orm import Session
from app.db.database import get_db, init_db
from app.db.models import Job, JobStatusEnum, Document
import json

# Inicializar BD na startup
@app.on_event("startup")
async def startup():
    init_db()

@app.post("/api/ingest/upload")
async def upload_with_prompt(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user_prompt: str | None = None,
    structured: bool = False,
    fast: bool = False,
    no_llm: bool = False,
    db: Session = Depends(get_db),
):
    """Upload PDF com armazenamento em BD."""
    safe_name = _validate_pdf_filename(file.filename)
    
    # Criar registro de job
    job = Job(
        status=JobStatusEnum.PENDING.value,
        prompt=sanitize_prompt(user_prompt) if user_prompt else None,
        path=target_path,
        structured=int(structured),
        fast=int(fast),
        no_llm=int(no_llm),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    
    # Enviar para fila de processamento
    background_tasks.add_task(process_job, job.id, db)
    
    return JSONResponse(status_code=202, content={
        'job_id': job.id,
        'status': 'accepted',
        'links': {
            'status': f'/api/ingest/status/{job.id}',
            'result': f'/api/ingest/result/{job.id}'
        }
    })

@app.get("/api/ingest/status/{job_id}")
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    """Obtém status do job do BD."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JSONResponse(content=job.to_dict())

def process_job(job_id: str, db: Session = Depends(get_db)):
    """Processa job e atualiza BD."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        return
    
    job.status = JobStatusEnum.RUNNING.value
    db.commit()
    
    try:
        doc = process_pdf_to_document(
            pdf_path=job.path,
            structured=bool(job.structured),
            fast=bool(job.fast),
            grouped=False,
            no_llm=bool(job.no_llm),
        )
        
        # Salvar documento e seus dados no BD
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
    except Exception as e:
        job.status = JobStatusEnum.FAILED.value
        job.error = str(e)
        db.commit()
```

## 7. Consultas Úteis no DBeaver

Depois de processar alguns PDFs, você pode visualizar os dados:

```sql
-- Ver todos os jobs
SELECT id, status, created_at, processing_metadata->'token_usage' as tokens
FROM jobs
ORDER BY created_at DESC;

-- Ver documentos processados
SELECT 
  d.title, 
  d.document_id, 
  d.metadata->'token_usage'->>'total_tokens' as total_tokens,
  COUNT(s.id) as num_sections
FROM documents d
LEFT JOIN sections s ON d.id = s.document_id
GROUP BY d.id, d.title, d.document_id, d.metadata
ORDER BY d.created_at DESC;

-- Análise de custos acumulados
SELECT 
  SUM((d.metadata->'token_usage'->>'total_tokens_in')::INT) as total_input_tokens,
  SUM((d.metadata->'token_usage'->>'total_tokens_out')::INT) as total_output_tokens,
  SUM((d.metadata->'token_usage'->>'total_tokens')::INT) as total_tokens,
  COUNT(d.id) as num_documents
FROM documents d;

-- Performance por backend
SELECT 
  d.metadata->>'backend' as backend,
  AVG((d.metadata->'token_usage'->>'total_tokens')::INT) as avg_tokens,
  COUNT(d.id) as count
FROM documents d
GROUP BY d.metadata->>'backend';
```

## 8. Próximos Passos: Fila de Mensagens (Redis + Celery)

Para aplicações em produção com alta concorrência, integre:

1. **Redis** para fila de jobs
2. **Celery** para workers distribuídos

Exemplo estrutura:

```python
# app/tasks/tasks.py
from celery import Celery

celery_app = Celery(
    "educom_ai",
    broker="redis://localhost:6379/0",
    backend="redis://localhost:6379/1"
)

@celery_app.task
def process_pdf_task(job_id: str, pdf_path: str):
    """Task assíncrona para processar PDF."""
    # Processar...
    # Atualizar BD
    pass
```

Isso permite:
- Escalabilidade horizontal (múltiplos workers)
- Retry automático em caso de falha
- Rastreamento de progresso
- Processamento assíncrono robusto

---

## Referências

- **SQLAlchemy ORM**: https://docs.sqlalchemy.org/
- **PostgreSQL**: https://www.postgresql.org/docs/
- **DBeaver Docs**: https://dbeaver.io/docs/
- **Celery Tasks**: https://docs.celeryproject.io/
