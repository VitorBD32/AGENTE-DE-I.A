from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Union
from enum import Enum
from pydantic import BaseModel, Field, model_validator


# =====================================================================
# 1. Modelos Básicos e de Compatibilidade com o Pipeline Existente
# =====================================================================

class RelationshipType(str, Enum):
    """
    Tipos de relacionamentos semânticos e hierárquicos (IREFERENCE).
    Define as arestas direcionadas entre nós conceituais no Modelo Conceitual.
    """
    PART_OF = "part_of"         # Composição: "é parte de"
    TYPE_OF = "type_of"         # Classificação/Taxonomia: "é um tipo de"
    IMPLIES = "implies"         # Semântica de domínio: "implica em"
    USES = "uses"               # Semântica de domínio: "utiliza"
    ASSOCIATED_WITH = "associated_with"  # Associação genérica


class ConceptRelationship(BaseModel):
    """
    Mapeia a classe IREFERENCE do metamodelo EDUCOM.
    Representa uma aresta de relacionamento hierárquico ou semântico no grafo conceitual.
    """
    source: Optional[str] = None
    target: Optional[str] = None
    source_concept_id: Optional[str] = None
    target_concept_id: Optional[str] = None
    type: Optional[str] = None
    relation_type: Optional[RelationshipType] = None
    description: Optional[str] = None

    @model_validator(mode="after")
    def _sync_fields(self) -> "ConceptRelationship":
        if self.source and not self.source_concept_id:
            self.source_concept_id = self.source
        elif self.source_concept_id and not self.source:
            self.source = self.source_concept_id

        if self.target and not self.target_concept_id:
            self.target_concept_id = self.target
        elif self.target_concept_id and not self.target:
            self.target = self.target_concept_id

        if self.relation_type is None:
            if self.type:
                normalized = self.type.strip().lower().replace("-", "_")
                try:
                    self.relation_type = RelationshipType(normalized)
                except ValueError:
                    self.relation_type = RelationshipType.ASSOCIATED_WITH
            else:
                self.relation_type = RelationshipType.ASSOCIATED_WITH
        elif self.type is None:
            self.type = self.relation_type.value.replace("_", "-")

        return self


class Concept(BaseModel):
    """
    Mapeia a classe ICONCEPT do metamodelo EDUCOM.
    Representa um nó conceitual atômico pertencente a um módulo de ensino.
    """
    id: str
    name: str
    definition: Optional[str] = None
    description: Optional[str] = ""
    related_terms: List[str] = Field(default_factory=list)
    importance_score: Optional[float] = None
    relationships: List[ConceptRelationship] = Field(default_factory=list)


class Quiz(BaseModel):
    """Questão de avaliação gerada pelo Agente de IA para a camada de Assessment."""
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
    """Modelo para cards móveis pedagógicos."""
    id: Optional[str] = None
    title: str
    content: str
    type: Optional[str] = "concept"
    concepts: List[str] = Field(default_factory=list)
    image_prompt: Optional[str] = None


class CDTCategory(str, Enum):
    """Categorias da Component Display Theory (CDT) no Modelo Instrucional (MI)."""
    CONCEPT = "concept"         # Definição e atributos do conceito
    FACT = "fact"               # Dados concretos, terminologia ou datas
    PROCEDURE = "procedure"     # Passo a passo ou algoritmo
    PRINCIPLE = "principle"     # Causa-efeito, leis ou diretrizes


class InformationItem(BaseModel):
    """
    Mapeia os Itens de Informação (InformationItem) associados a um conceito na CDT.
    """
    id: str
    concept_id: str
    category: CDTCategory = CDTCategory.CONCEPT
    title: str
    content: str
    order: int = 1


class InstructionalCategory(str, Enum):
    """Categorias de Elementos Instrucionais no Modelo Instrucional (MI)."""
    EXPLANATORY = "explanatory" # Exemplos, dicas de estudo, analogias
    EXPLORATORY = "exploratory" # Sugestões de simulações, cenários aplicados
    ASSESSMENT = "assessment"   # Testes para medir evolução do aprendizado


class InstructionalElement(BaseModel):
    """
    Mapeia a classe InstructionalElement do metamodelo EDUCOM.
    Contém recursos didáticos complementares, mídias e bancos de avaliação.
    """
    id: str
    concept_id: Optional[str] = None
    module_id: Optional[str] = None
    category: InstructionalCategory = InstructionalCategory.EXPLANATORY
    title: str
    content: str
    quizzes: List[Quiz] = Field(default_factory=list)
    media_urls: List[str] = Field(default_factory=list)


class ConceptItem(BaseModel):
    """Conceito atômico do domínio (formato PIM EDUCOM-ML)."""
    id: str
    name: str
    description: Optional[str] = None
    ground_quote: Optional[str] = None
    source_chunk_ids: List[str] = Field(default_factory=list)


class Module(BaseModel):
    """
    Mapeia a classe MODULE do metamodelo EDUCOM.
    Representa um módulo de ensino conciso agrupando conceitos e recursos didáticos.
    """
    id: str
    title: str
    summary: Optional[str] = ""
    page_range: Optional[List[int]] = None
    concepts: List[Union[ConceptItem, Concept, str]] = Field(default_factory=list)
    information_items: List[InformationItem] = Field(default_factory=list)
    instructional_elements: List[InstructionalElement] = Field(default_factory=list)


class KnowledgeDomain(BaseModel):
    """
    Mapeia a classe raiz IKNOWLEDGEDOMAIN do metamodelo EDUCOM.
    Responsável por registrar os metadados globais do domínio de conhecimento modelado.
    """
    domain_id: str = "d_01"
    name_domain: str = "Domínio de Conhecimento"
    author: Optional[str] = "Docente"
    creation_date: Optional[str] = None
    description: Optional[str] = ""
    modules: List[Module] = Field(default_factory=list)


class Domain(BaseModel):
    """Domínio temático do Modelo Conceitual (formato PIM EDUCOM-ML)."""
    domain_id: str = "d_01"
    name_domain: str = "Geral"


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
    ground_quote: Optional[str] = None
    source_chunk_ids: List[str] = Field(default_factory=list)


class EducomQuiz(BaseModel):
    """
    Item avaliativo ancorado textualmente com mitigação de alucinação (Seção 4.4.2 do TCC).
    """
    id: Optional[str] = None
    module_id: Optional[str] = None
    concept_id: Optional[str] = None
    question: str
    options: List[str] = Field(default_factory=list)
    correct_answer: str
    justification: str
    ground_quote: Optional[str] = None
    source_chunk_ids: List[str] = Field(default_factory=list)


class ConceptualModel(BaseModel):
    """
    Modelo Conceitual (MC) da EDUCOM.ML.
    Encapsula o domínio e o grafo unificado de relacionamentos e módulos.
    """
    domain: Optional[Union[Domain, KnowledgeDomain]] = None
    modules: List[Module] = Field(default_factory=list)
    relationships: List[ConceptRelationship] = Field(default_factory=list)


class InstructionalModel(BaseModel):
    """
    Modelo Instrucional (MI) da EDUCOM.ML.
    Refinamento didático com módulos, itens CDT e avaliações ancoradas.
    """
    domain_id: Optional[str] = "d_01"
    modules: List[Module] = Field(default_factory=list)
    quizzes: List[Union[EducomQuiz, Quiz]] = Field(default_factory=list)
    cdt_cards: List[CDTCard] = Field(default_factory=list)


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
    web_enrichment: Optional[dict] = None
    information_items: List[InformationItem] = Field(default_factory=list)
    instructional_elements: List[InstructionalElement] = Field(default_factory=list)


class Document(BaseModel):
    document_id: str
    title: str
    source_file: Optional[str] = None
    processing_date: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    sections: List[Section] = Field(default_factory=list)
    global_concepts: List[str] = Field(default_factory=list)
    total_pages: Optional[int] = None
    conceptual_model: Optional[ConceptualModel] = None
    instructional_model: Optional[InstructionalModel] = None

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


class EducomMetadata(BaseModel):
    """Metadados de rastreabilidade, tokens e cobertura vetorial RAG."""
    structured: bool = True
    llm_backend: str = "unknown"
    execution_mode: str = "unknown"
    embedding_model: str = "all-MiniLM-L6-v2"
    token_usage: Dict[str, Any] = Field(default_factory=lambda: {"total_tokens": 0, "llm_calls": 0})
    rag_chunks_created: int = 0
    source_file: Optional[str] = None
    processing_date: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    pipeline_config: Dict[str, Any] = Field(default_factory=dict)
    audit_stats: Dict[str, Any] = Field(default_factory=lambda: {
        "total_quizzes_generated": 0,
        "llm_quizzes_evaluated": 0,
        "exact_quote_matches": 0,
        "rejected_ungrounded_quizzes": 0,
        "extractive_fallback_quizzes": 0,
        "quote_exact_match_rate": 0.0,
        "structural_pydantic_valid": True,
    })


class EducomPIMDocument(BaseModel):
    """
    Artefato PIM (Platform Independent Model) consolidado em JSON unificado
    conforme definido no Capítulo 4 do TCC.
    """
    metadata: EducomMetadata = Field(default_factory=EducomMetadata)
    conceptual_model: ConceptualModel = Field(default_factory=ConceptualModel)
    instructional_model: InstructionalModel = Field(default_factory=InstructionalModel)
