from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

class Concept(BaseModel):
    id: str
    name: str

class Quiz(BaseModel):
    question: str
    type: str  # "multiple_choice" or "essay"
    options: List[str] = []  # For multiple choice
    correct_answer: str
    justification: str

class MobileCard(BaseModel):
    title: str
    content: str

class Section(BaseModel):
    id: str
    title: str
    page_range: Optional[List[int]] = None
    summary: str
    concepts: List[Concept]
    mobile_cards: List[MobileCard]
    quizzes: List[Quiz]
    processed_content: Optional[str] = None
    web_enrichment: Optional[dict] = None

class Document(BaseModel):
    document_id: str
    title: str
    source_file: Optional[str] = None
    metadata: dict
    sections: List[Section]
    processing_date: Optional[datetime] = None

class Question(BaseModel):
    id: str
    question: str
    options: List[str] = []
    answer: str
    justification: str
    type: str = "multiple_choice"