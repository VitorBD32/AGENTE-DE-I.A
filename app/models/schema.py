from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


# =====================================================================
# Modelos Básicos e de Compatibilidade com o Pipeline Existente
# =====================================================================

class Concept(BaseModel):
    id: str
    name: str
    definition: Optional[str] = None
    related_terms: List[str] = Field(default_factory=list)
    importance_score: Optional[float] = None


class Quiz(BaseModel):
    id: Optional[str] = None
    question: str
    type: str = "multiple_choice"
    options: List[str] = Field(default_factory=list)
    correct_answer: str = ""
    justification: str = ""
    difficulty: Optional[str] = None
    concepts_tested: List[str] = Field(default_factory=list)
    ground_quote: Optional[str] = None


class MobileCard(BaseModel):
    id: Optional[str] = None
    title: str
    content: str
    type: Optional[str] = "concept"
    concepts: List[str] = Field(default_factory=list)
    image_prompt: Optional[str] = None


class Section(BaseModel):
    id: str
    title: str
    page_range: Optional[List[int]] = None
    summary: str = ""
    concepts: List[Concept] = Field(default_factory=list)
    mobile_cards: List[MobileCard] = Field(default_factory=list)
    quizzes: List[Quiz] = Field(default_factory=list)
    dates: List[Dict[str, Any]] = Field(default_factory=list)
    processed_content: Optional[str] = None
    learning_objectives: List[str] = Field(default_factory=list)
    word_count: Optional[int] = None


class Document(BaseModel):
    document_id: str
    title: str
    source_file: Optional[str] = None
    processing_date: datetime = Field(default_factory=datetime.now)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    sections: List[Section] = Field(default_factory=list)
    global_concepts: List[str] = Field(default_factory=list)
    total_pages: Optional[int] = None

    def to_pim_dict(self) -> Dict[str, Any]:
        """Converte este documento para a estrutura PIM EDUCOM-ML unificada."""
        from app.pipelines.educom_rag_pipeline import convert_document_to_pim
        return convert_document_to_pim(self).model_dump(mode="json")


class Question(BaseModel):
    id: str
    question: str
    options: List[str] = Field(default_factory=list)
    answer: str
    justification: str
    type: str = "multiple_choice"


class QuestionsResult(BaseModel):
    job_id: str
    generated_by_prompt: bool = True
    prompt_preview: str = ""
    questions: List[Question] = Field(default_factory=list)


class ChatSessionCreate(BaseModel):
    document_id: str


class ChatMessageRequest(BaseModel):
    content: str


class ChatMessageResponse(BaseModel):
    id: str
    role: str
    content: str
    created_at: datetime


class ChatSessionResponse(BaseModel):
    id: str
    document_id: str
    created_at: datetime
    messages: List[ChatMessageResponse] = Field(default_factory=list)


# =====================================================================
# Metamodelo EDUCOM-ML: PIM (Platform Independent Model)
# Conforme Seção 3.4.3 e Código 3.4 da Monografia do TCC
# =====================================================================

class EducomMetadata(BaseModel):
    """Metadados de rastreabilidade, tokens e cobertura vetorial RAG."""
    structured: bool = True
    token_usage: Dict[str, Any] = Field(default_factory=lambda: {"total_tokens": 0, "llm_calls": 0})
    rag_chunks_created: int = 0
    source_file: Optional[str] = None
    processing_date: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class Domain(BaseModel):
    """Domínio temático do Modelo Conceitual."""
    domain_id: str = "d_01"
    name_domain: str = "Geral"


class ConceptItem(BaseModel):
    """Conceito atômico do domínio."""
    id: str
    name: str
    description: Optional[str] = None


class ConceptRelationship(BaseModel):
    """Relação semântica entre conceitos (part-of, type-of, implies, uses)."""
    source: str
    target: str
    type: Literal["part-of", "type-of", "implies", "uses"]


class Module(BaseModel):
    """Módulo instrucional/seção mapeada no Modelo Conceitual."""
    id: str
    title: str
    concepts: List[ConceptItem] = Field(default_factory=list)


class ConceptualModel(BaseModel):
    """Modelo Conceitual (MC) - O QUÊ ensinar (Taxonomia e Relações)."""
    domain: Domain = Field(default_factory=Domain)
    modules: List[Module] = Field(default_factory=list)
    relationships: List[ConceptRelationship] = Field(default_factory=list)


class CDTCard(BaseModel):
    """
    Microcard pedagógico classificado segundo a Component Display Theory (Merrill, 1983).
    Categorias: concept, fact, procedure, principle.
    """
    id: Optional[str] = None
    concept_id: str
    category: Literal["concept", "fact", "procedure", "principle"]
    title: str
    content: str
    explanatory: Optional[str] = None
    exploratory: Optional[str] = None


class EducomQuiz(BaseModel):
    """
    Item avaliativo ancorado textualmente com mitigação de alucinação (Código 3.3 e 3.4).
    """
    id: Optional[str] = None
    module_id: Optional[str] = None
    concept_id: Optional[str] = None
    question: str
    options: List[str] = Field(default_factory=list)
    correct_answer: str
    justification: str
    ground_quote: Optional[str] = None


class InstructionalModel(BaseModel):
    """Modelo Instrucional (MI) - COMO ensinar (CDT de Merrill e Avaliações Ancoradas)."""
    quizzes: List[EducomQuiz] = Field(default_factory=list)
    cdt_cards: List[CDTCard] = Field(default_factory=list)


class EducomPIMDocument(BaseModel):
    """
    Artefato PIM (Platform Independent Model) consolidado em JSON unificado
    conforme definido no Capítulo 3 do TCC.
    """
    metadata: EducomMetadata = Field(default_factory=EducomMetadata)
    conceptual_model: ConceptualModel = Field(default_factory=ConceptualModel)
    instructional_model: InstructionalModel = Field(default_factory=InstructionalModel)
