from sqlalchemy.orm import Session
from app.models.schema import Document as SchemaDocument
from app.db.models import Document, Section, Concept, Quiz, MobileCard
import uuid

def save_document_full_relational(db: Session, pydantic_doc: SchemaDocument):
    """
    Recebe o Pydantic Document (com JSON estruturado extraído pelo LLM) e 
    persiste nas tabelas relacionais do PostgreSQL (Document, Section, Concept, etc).
    """
    # 1. Verificar se já existe e apagar para evitar erros de restrição única (que causam o crash de encoding)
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
    db.flush()  # Para obter o ID gerado se necessário
    
    # 2. Iterar sobre as Sections
    for sec in pydantic_doc.sections:
        # Pydantic schema para as seções
        db_sec = Section(
            id=f"{db_doc.id}_{sec.id}",
            document_id=db_doc.id,
            title=sec.title,
            page_range=sec.page_range,
            summary=sec.summary,
            processed_content=sec.processed_content
        )
        db.add(db_sec)
        
        # 3. Iterar sobre Concepts
        for concept in sec.concepts:
            db_concept = Concept(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                name=concept.name
            )
            db.add(db_concept)
            
        # 4. Iterar sobre Quizzes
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
            
        # 5. Iterar sobre MobileCards
        for card in sec.mobile_cards:
            db_card = MobileCard(
                id=str(uuid.uuid4()),
                section_id=db_sec.id,
                title=card.title,
                content=card.content,
                image_prompt=card.image_prompt
            )
            db.add(db_card)
            
    # Commitar todas as inserções de uma vez
    db.commit()
    return db_doc

def create_chat_session(db: Session, document_id: str) -> str:
    """Cria uma nova sessão de chat para um documento específico."""
    session_id = str(uuid.uuid4())
    from app.db.models import ChatSession
    db_session = ChatSession(
        id=session_id,
        document_id=document_id
    )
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
    messages = db.query(ChatMessage).filter(ChatMessage.session_id == session_id).order_by(ChatMessage.created_at.desc()).limit(limit).all()
    # Retorna em ordem cronológica para o LLM entender o fluxo
    return messages[::-1]

def save_feedback(db: Session, section_id: str, is_positive: int):
    """Salva o feedback do usuário (👍/👎) para uma seção no Banco de Dados."""
    from app.db.models import Feedback
    fb = Feedback(
        id=str(uuid.uuid4()),
        section_id=section_id,
        is_positive=is_positive
    )
    db.add(fb)
    db.commit()
    return fb
