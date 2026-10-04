from datetime import datetime
# pyrefly: ignore [missing-import]
from sqlalchemy import Column, String, DateTime, JSON, Enum, ForeignKey, Integer
# pyrefly: ignore [missing-import]
from sqlalchemy.ext.declarative import declarative_base
# pyrefly: ignore [missing-import]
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
    
    # Metadados estruturados (mapeado como doc_metadata para evitar conflito com Base.metadata no SQLAlchemy 2.0)
    doc_metadata = Column("metadata", JSON, nullable=True)  # {structured, fast, grouped, no_llm, token_usage}
    
    # Resultado em JSON (serializado)
    content_json = Column(JSON, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relacionamentos
    job = relationship("Job", back_populates="documents")
    sections = relationship("Section", back_populates="document")
    chat_sessions = relationship("ChatSession", back_populates="document")

    def __init__(self, **kwargs):
        if "metadata" in kwargs and "doc_metadata" not in kwargs:
            kwargs["doc_metadata"] = kwargs.pop("metadata")
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id": self.id,
            "job_id": self.job_id,
            "document_id": self.document_id,
            "title": self.title,
            "source_file": self.source_file,
            "processing_date": self.processing_date.isoformat() if self.processing_date else None,
            "metadata": self.doc_metadata,
            "content_json": self.content_json,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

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
    image_prompt = Column(String, nullable=True)
    
    section = relationship("Section", back_populates="cards")

class ChatSession(Base):
    """Modelo para sessão de chat vinculada a um documento."""
    __tablename__ = "chat_sessions"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    document = relationship("Document", back_populates="chat_sessions")
    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")

class ChatMessage(Base):
    """Modelo para mensagens de chat dentro de uma sessão."""
    __tablename__ = "chat_messages"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, ForeignKey("chat_sessions.id"), nullable=False)
    role = Column(String, nullable=False)  # 'user' ou 'assistant'
    content = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    session = relationship("ChatSession", back_populates="messages")

class Feedback(Base):
    """Modelo para armazenar o feedback do usuário sobre o processamento de IA (Módulo de Ajuste e Aprendizado)."""
    __tablename__ = "feedbacks"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    section_id = Column(String, ForeignKey("sections.id"), nullable=False)
    is_positive = Column(Integer)  # 1 para positivo, 0 para negativo
    comment = Column(String, nullable=True)  # Comentário textual do usuário
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentLearning(Base):
    """
    Memória persistente de autoaperfeiçoamento do agente.
    
    Armazena lições aprendidas via:
    - Reflexão automática pós-geração (heurísticas de qualidade)
    - Feedback negativo do usuário (👎 + comentário)
    - Regras salvas manualmente pelo usuário
    """
    __tablename__ = "agent_learnings"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    category = Column(String, nullable=False, default="general")
    # Categorias possíveis: "quiz" | "concept" | "summary" | "card" | "general"
    lesson = Column(String, nullable=False)  # Texto da lição aprendida
    score = Column(Integer, default=5)       # Relevância 0-10 (aumenta com feedbacks correlatos)
    source = Column(String, nullable=True)   # "feedback_negativo" | "reflexao_automatica" | "usuario"
    created_at = Column(DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            "id": self.id,
            "category": self.category,
            "lesson": self.lesson,
            "score": self.score,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

