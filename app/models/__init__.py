"""
Módulo de modelos e contratos de dados do Agente Educom-AI.
"""
from app.models.schema import (
    Concept,
    Quiz,
    MobileCard,
    Section,
    Document,
    Question,
    QuestionsResult,
    Domain,
    ConceptItem,
    ConceptRelationship,
    Module,
    ConceptualModel,
    CDTCard,
    EducomQuiz,
    InstructionalModel,
    EducomMetadata,
    EducomPIMDocument,
)
from app.models.model_manager import ModelManager, DocumentMapper

__all__ = [
    "Concept",
    "Quiz",
    "MobileCard",
    "Section",
    "Document",
    "Question",
    "QuestionsResult",
    "Domain",
    "ConceptItem",
    "ConceptRelationship",
    "Module",
    "ConceptualModel",
    "CDTCard",
    "EducomQuiz",
    "InstructionalModel",
    "EducomMetadata",
    "EducomPIMDocument",
    "ModelManager",
    "DocumentMapper",
]
