from sqlalchemy.orm import Session
from app.models.schema import Document as SchemaDocument
from app.db.models import Document, Section, Concept, Quiz, MobileCard
import uuid

def save_document_full_relational(db: Session, pydantic_doc: SchemaDocument):
    """
    Recebe o Pydantic Document (com JSON estruturado extraído pelo LLM) e 
    persiste nas tabelas relacionais do SQLite (Document, Section, Concept, etc).
    """
    # 1. Verificar se já existe e apagar para evitar erros de restrição única
    existing_doc = db.query(Document).filter(Document.document_id == pydantic_doc.document_id).first()
    if existing_doc:
        db.delete(existing_doc)
        db.flush()

    # 2. Salvar o Documento principal
    db_doc = Document(
        document_id=pydantic_doc.document_id,
        title=pydantic_doc.title,
        source_file=pydantic_doc.source_file,
        processing_date=pydantic_doc.processing_date,
        doc_metadata=pydantic_doc.metadata,
        content_json=pydantic_doc.model_dump(mode="json")
    )
    db.add(db_doc)
    db.flush()
    
    # 3. Iterar sobre as Sections
    for sec in pydantic_doc.sections:
        db_sec = Section(
            id=f"{db_doc.id}_{sec.id}",
            document_id=db_doc.id,
            title=sec.title,
            page_range=sec.page_range,
            summary=sec.summary,
            processed_content=sec.processed_content
        )
        db.add(db_sec)
        
        # 4. Concepts
        for concept in sec.concepts:
            db_concept = Concept(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                name=concept.name
            )
            db.add(db_concept)
            
        # 5. Quizzes
        for quiz in sec.quizzes:
            db_quiz = Quiz(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                question=quiz.question,
                type=quiz.type,
                options=quiz.options,
                correct_answer=quiz.correct_answer,
                justification=quiz.justification
            )
            db.add(db_quiz)
            
        # 6. MobileCards
        for card in sec.mobile_cards:
            db_card = MobileCard(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                title=card.title,
                content=card.content,
                image_prompt=getattr(card, "image_prompt", None)
            )
            db.add(db_card)
            
    db.commit()
    return db_doc


def save_audited_document_to_db(db: Session, pydantic_doc: SchemaDocument, audit_result=None, job_id: str = None):
    """
    Persiste o documento auditado e certificado pelo ContentReviewerAgent no PostgreSQL (educom_ai_db).
    Salva metadados de fidelidade, status de auditoria e JSON estruturado nas tabelas relacionais.
    """
    # 1. Verificar se já existe e apagar para evitar violação de restrição única
    existing_doc = db.query(Document).filter(Document.document_id == pydantic_doc.document_id).first()
    if existing_doc:
        db.delete(existing_doc)
        db.flush()

    # 2. Metadados consolidados com auditoria
    meta = dict(pydantic_doc.metadata or {})
    if audit_result:
        if hasattr(audit_result, "model_dump"):
            meta["audit"] = audit_result.model_dump(mode="json")
        elif isinstance(audit_result, dict):
            meta["audit"] = audit_result

    # 3. Salvar o Documento principal
    db_doc = Document(
        id=str(uuid.uuid4()),
        job_id=job_id,
        document_id=pydantic_doc.document_id,
        title=pydantic_doc.title,
        source_file=pydantic_doc.source_file,
        processing_date=pydantic_doc.processing_date,
        doc_metadata=meta,
        content_json=pydantic_doc.model_dump(mode="json")
    )
    db.add(db_doc)
    db.flush()

    # 4. Iterar sobre as Sections
    for sec in pydantic_doc.sections:
        db_sec = Section(
            id=f"{db_doc.id}_{sec.id}",
            document_id=db_doc.id,
            title=sec.title,
            page_range=sec.page_range,
            summary=sec.summary,
            processed_content=sec.processed_content
        )
        db.add(db_sec)

        # 5. Concepts
        for concept in sec.concepts:
            db_concept = Concept(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                name=concept.name
            )
            db.add(db_concept)

        # 6. Quizzes
        for quiz in sec.quizzes:
            db_quiz = Quiz(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                question=quiz.question,
                type=quiz.type,
                options=quiz.options,
                correct_answer=quiz.correct_answer,
                justification=quiz.justification
            )
            db.add(db_quiz)

        # 7. MobileCards
        for card in sec.mobile_cards:
            db_card = MobileCard(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                title=card.title,
                content=card.content,
                image_prompt=getattr(card, "image_prompt", None)
            )
            db.add(db_card)

    db.commit()
    db.refresh(db_doc)
    return db_doc



def create_chat_session(db: Session, document_id: str) -> str:
    """Cria uma nova sessão de chat para um documento específico."""
    session_id = str(uuid.uuid4())
    from app.db.models import ChatSession
    db_session = ChatSession(id=session_id, document_id=document_id)
    db.add(db_session)
    db.commit()
    return session_id


def add_chat_message(db: Session, session_id: str, role: str, content: str):
    """Adiciona uma mensagem ao histórico da sessão."""
    from app.db.models import ChatMessage
    msg = ChatMessage(
        id=str(uuid.uuid4()),
        session_id=session_id,
        role=role,
        content=content
    )
    db.add(msg)
    db.commit()
    return msg


def get_chat_history(db: Session, session_id: str, limit: int = 10):
    """Obtém as últimas 'limit' mensagens da sessão para o RAG/Contexto."""
    from app.db.models import ChatMessage
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
        .all()
    )
    return messages[::-1]


def save_feedback(db: Session, section_id: str, is_positive: int, comment: str = ""):
    """
    Salva o feedback do usuário (👍/👎) para uma seção.
    Se negativo com comentário, registra automaticamente como lição aprendida.
    """
    from app.db.models import Feedback
    fb = Feedback(
        id=str(uuid.uuid4()),
        section_id=section_id,
        is_positive=is_positive,
        comment=comment or None,
    )
    db.add(fb)
    db.commit()
    
    # Loop de Autoaperfeiçoamento: feedback negativo → lição aprendida
    if not is_positive and comment and comment.strip():
        from app.core.agent_memory import save_learning
        save_learning(
            db,
            lesson=comment.strip(),
            category="general",
            source="feedback_negativo",
            score=0.8,
        )
    return fb


# ──────────────────────────────────────────────────────────────────────────────
# Gerenciamento da Memória do Agente
# ──────────────────────────────────────────────────────────────────────────────

def get_all_learnings(db: Session, limit: int = 100):
    """Retorna todas as lições aprendidas ordenadas por score."""
    from app.db.models import AgentLearning
    return (
        db.query(AgentLearning)
        .order_by(AgentLearning.score.desc(), AgentLearning.created_at.desc())
        .limit(limit)
        .all()
    )


def get_learnings_by_category(db: Session, category: str):
    """Retorna lições de uma categoria específica."""
    from app.db.models import AgentLearning
    return (
        db.query(AgentLearning)
        .filter(AgentLearning.category == category)
        .order_by(AgentLearning.score.desc())
        .all()
    )


def clear_all_learnings(db: Session) -> int:
    """Remove todas as lições (reset da memória). Retorna quantas foram deletadas."""
    from app.db.models import AgentLearning
    count = db.query(AgentLearning).count()
    db.query(AgentLearning).delete()
    db.commit()
    return count
