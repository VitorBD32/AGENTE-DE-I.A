import pytest
from app.models.schema import (
    RelationshipType,
    ConceptRelationship,
    Concept,
    CDTCategory,
    InformationItem,
    InstructionalCategory,
    InstructionalElement,
    Quiz,
    Module,
    ConceptualModel,
    InstructionalModel,
    Document,
    Section,
    MobileCard,
)

def test_conceptual_model_schema():
    c1 = Concept(id="c_1", name="Algoritmos", description="Sequência de passos")
    c2 = Concept(id="c_2", name="Estruturas de Repetição", description="Laços for e while")
    
    rel = ConceptRelationship(
        source_concept_id=c2.id,
        target_concept_id=c1.id,
        relation_type=RelationshipType.PART_OF,
        description="Estruturas de repetição são parte de algoritmos"
    )
    c2.relationships.append(rel)
    
    mod = Module(
        id="mod_1",
        title="Fundamentos de Programação",
        summary="Módulo introdutório",
        concepts=[c1, c2]
    )
    
    from app.models.schema import KnowledgeDomain
    kd = KnowledgeDomain(
        domain_id="d_01",
        name_domain="Programação Estruturada",
        author="Prof. Silva",
        modules=[mod]
    )
    
    cm = ConceptualModel(domain=kd, modules=[mod], relationships=[rel])
    assert cm.domain.name_domain == "Programação Estruturada"
    assert len(cm.modules) == 1
    assert cm.modules[0].concepts[1].relationships[0].relation_type == RelationshipType.PART_OF
    assert cm.modules[0].concepts[0].name == "Algoritmos"

def test_instructional_model_cdt_schema():
    info_item_fact = InformationItem(
        id="info_1",
        concept_id="c_1",
        category=CDTCategory.FACT,
        title="História de Algoritmos",
        content="O termo provém do matemático Al-Khwarizmi.",
        order=1
    )
    info_item_proc = InformationItem(
        id="info_2",
        concept_id="c_1",
        category=CDTCategory.PROCEDURE,
        title="Construção de Laço",
        content="Passo 1: inicializar; Passo 2: testar condição; Passo 3: incrementar.",
        order=2
    )
    
    quiz = Quiz(
        question="Qual a função de um laço de repetição?",
        type="multiple_choice",
        options=["A) Repetir comandos", "B) Parar o programa", "C) Declarar variável", "D) Nenhuma"],
        correct_answer="A) Repetir comandos",
        justification="Laços executam blocos de código repetidamente."
    )
    
    inst_elem = InstructionalElement(
        id="elem_1",
        concept_id="c_1",
        category=InstructionalCategory.ASSESSMENT,
        title="Avaliação Conceitual",
        content="Teste de fixação",
        quizzes=[quiz]
    )
    
    mod = Module(
        id="mod_1",
        title="Módulo 1",
        information_items=[info_item_fact, info_item_proc],
        instructional_elements=[inst_elem]
    )
    
    im = InstructionalModel(modules=[mod])
    assert len(im.modules[0].information_items) == 2
    assert im.modules[0].information_items[0].category == CDTCategory.FACT
    assert im.modules[0].information_items[1].category == CDTCategory.PROCEDURE
    assert im.modules[0].instructional_elements[0].quizzes[0].correct_answer == "A) Repetir comandos"

def test_document_full_educom_integration():
    doc = Document(
        document_id="doc_test_123",
        title="apostila.pdf",
        metadata={"pipeline": "EDUCOM_RAG"},
        sections=[
            Section(
                id="sec_1",
                title="Capítulo 1",
                summary="Resumo inicial",
                concepts=[Concept(id="c_1", name="Introdução")],
                mobile_cards=[MobileCard(title="Intro", content="Conteúdo card")],
                quizzes=[Quiz(question="Q1?", correct_answer="A", justification="J1")]
            )
        ]
    )
    assert doc.document_id == "doc_test_123"
    assert len(doc.sections) == 1
    assert doc.sections[0].concepts[0].name == "Introdução"
