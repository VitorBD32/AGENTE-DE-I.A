from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
import os
from app.db.models import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./educom_ai.db")

# Força UTF-8 na conexão para evitar erros com mensagens em português do PostgreSQL
connect_args = {}
if DATABASE_URL.startswith("postgresql"):
    connect_args = {"options": "-c client_encoding=utf8"}

engine = create_engine(
    DATABASE_URL,
    echo=False,  # Desativa o echo SQL para não poluir a saída
    pool_pre_ping=True,
    connect_args=connect_args,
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