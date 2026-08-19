from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from enum import Enum

# ==========================================
# 1. EDUCOM.ML - Metamodelo Estrito
# ==========================================

class RelationshipType(str, Enum):
    """Tipos de relacionamentos entre conceitos no Modelo Conceitual (MC)."""
    PART_OF = "part_of"         # Composição: "é parte de"
    TYPE_OF = "type_of"         # Classificação/Taxonomia: "é um tipo de"
    IMPLIES = "implies"         # Semântica de domínio: "implica em"
    USES = "uses"               # Semântica de domínio: "utiliza"
    ASSOCIATED_WITH = "associated_with"  # Associação genérica

class ConceptRelationship(BaseModel):
    """Relacionamento explícito entre nós conceituais."""
    source_concept_id: str
    target_concept_id: str
    relation_type: RelationshipType = RelationshipType.ASSOCIATED_WITH
    description: Optional[str] = None

class Concept(BaseModel):
    """Conceito atômico extraído no Modelo Conceitual (MC)."""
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
    """Item de Informação associado a um conceito e categorizado na CDT."""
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
    """Questão de avaliação gerada pelo Agente de IA."""
    question: str
    type: str = "multiple_choice"  # "multiple_choice" ou "essay"
    options: List[str] = Field(default_factory=list)
    correct_answer: str = ""
    justification: str = ""

class InstructionalElement(BaseModel):
    """Elemento Instrucional complementar."""
    id: str
    concept_id: Optional[str] = None
    module_id: Optional[str] = None
    category: InstructionalCategory = InstructionalCategory.EXPLANATORY
    title: str
    content: str
    quizzes: List[Quiz] = Field(default_factory=list)
    media_urls: List[str] = Field(default_factory=list)

class Module(BaseModel):
    """Módulo de ensino segmentado no Modelo Conceitual e expandido no Modelo Instrucional."""
    id: str
    title: str
    summary: str = ""
    page_range: Optional[List[int]] = None
    concepts: List[Concept] = Field(default_factory=list)
    information_items: List[InformationItem] = Field(default_factory=list)
    instructional_elements: List[InstructionalElement] = Field(default_factory=list)

class ConceptualModel(BaseModel):
    """Modelo Conceitual (MC) - Extração de Domínio em Alto Nível."""
    modules: List[Module] = Field(default_factory=list)
    relationships: List[ConceptRelationship] = Field(default_factory=list)

class InstructionalModel(BaseModel):
    """Modelo Instrucional (MI) - Refinamento e Expansão Didática."""
    modules: List[Module] = Field(default_factory=list)

# ==========================================
# 2. Compatibilidade com Pipeline & MDE
# ==========================================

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