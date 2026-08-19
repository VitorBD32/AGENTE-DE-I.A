from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from enum import Enum

# =============================================================================
# 1. EDUCOM.ML - Metamodelo Estrito (Ref: Carvalho, 2025)
# =============================================================================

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
    source_concept_id: str
    target_concept_id: str
    relation_type: RelationshipType = RelationshipType.ASSOCIATED_WITH
    description: Optional[str] = None

class Concept(BaseModel):
    """
    Mapeia a classe ICONCEPT do metamodelo EDUCOM.
    Representa um nó conceitual atômico pertencente a um módulo de ensino.
    """
    id: str
    name: str
    description: Optional[str] = ""
    relationships: List[ConceptRelationship] = Field(default_factory=list)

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

class Quiz(BaseModel):
    """Questão de avaliação gerada pelo Agente de IA para a camada de Assessment."""
    question: str
    type: str = "multiple_choice"  # "multiple_choice" ou "essay"
    options: List[str] = Field(default_factory=list)
    correct_answer: str = ""
    justification: str = ""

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

class Module(BaseModel):
    """
    Mapeia a classe MODULE do metamodelo EDUCOM.
    Representa um módulo de ensino conciso agrupando conceitos e recursos didáticos.
    """
    id: str
    title: str
    summary: str = ""
    page_range: Optional[List[int]] = None
    concepts: List[Concept] = Field(default_factory=list)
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

class ConceptualModel(BaseModel):
    """
    Modelo Conceitual (MC) da EDUCOM.ML.
    Encapsula a raiz IKNOWLEDGEDOMAIN e o grafo unificado de relacionamentos (IREFERENCE).
    """
    domain: KnowledgeDomain = Field(default_factory=KnowledgeDomain)
    modules: List[Module] = Field(default_factory=list)
    relationships: List[ConceptRelationship] = Field(default_factory=list)

class InstructionalModel(BaseModel):
    """
    Modelo Instrucional (MI) da EDUCOM.ML.
    Refinamento e expansão didática sobre os módulos com itens CDT e avaliações.
    """
    domain_id: str = "d_01"
    modules: List[Module] = Field(default_factory=list)

# =============================================================================
# 2. Compatibilidade com Downstream & MDE
# =============================================================================

class MobileCard(BaseModel):
    title: str
    content: str

class Section(BaseModel):
    id: str
    title: str
    page_range: Optional[List[int]] = None
    summary: str = ""
    concepts: List[Concept] = Field(default_factory=list)
    mobile_cards: List[MobileCard] = Field(default_factory=list)
    quizzes: List[Quiz] = Field(default_factory=list)
    processed_content: Optional[str] = None
    web_enrichment: Optional[dict] = None
    information_items: List[InformationItem] = Field(default_factory=list)
    instructional_elements: List[InstructionalElement] = Field(default_factory=list)

class Document(BaseModel):
    document_id: str
    title: str
    source_file: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    sections: List[Section] = Field(default_factory=list)
    processing_date: Optional[datetime] = None
    conceptual_model: Optional[ConceptualModel] = None
    instructional_model: Optional[InstructionalModel] = None

class Question(BaseModel):
    id: str
    question: str
    options: List[str] = Field(default_factory=list)
    answer: str
    justification: str
    type: str = "multiple_choice"