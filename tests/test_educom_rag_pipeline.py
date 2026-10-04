"""
Testes unitários e de integração para o EducomRAGPipeline.
Validação das camadas descritas no TCC:
1. Ingestão e Cobertura Semântica (Fase 0)
2. Validação Estrutural e de Contrato de Dados (Pydantic / PIM / EDUCOM.ML)
3. Validação de Fidelidade e Controle de Alucinações (ground_quote e CDT Merrill)
4. Conformidade do JSON PIM Unificado
"""

import os
from unittest.mock import MagicMock, patch
import pytest
from app.pipelines.educom_rag_pipeline import EducomRAGPipeline, convert_document_to_pim
from app.models.schema import (
    EducomPIMDocument,
    Document,
    Section,
    Concept,
    MobileCard,
    Quiz,
    ConceptualModel,
    InstructionalModel,
    CDTCategory,
    InstructionalCategory,
)
from fastapi.testclient import TestClient
from app.api import app


@pytest.fixture
def sample_pdf_path():
    path = "tests/fixtures/sample.pdf"
    assert os.path.exists(path), f"Arquivo de teste não encontrado: {path}"
    return path


@pytest.fixture
def mock_pipeline():
    with patch("app.pipelines.educom_rag_pipeline.get_vector_store") as mock_vs_getter:
        mock_vs = MagicMock()
        mock_vs.add_document_chunks.return_value = 5
        mock_vs.search.return_value = [
            {"id": "c1", "text": "Estruturas de Repetição em Python são usadas para iterar sobre coleções.", "similarity": 0.85}
        ]
        mock_vs_getter.return_value = mock_vs
        pipeline = EducomRAGPipeline(doc_id="test_doc")
        pipeline.vector_store = mock_vs
        yield pipeline


def test_phase0_ingest(mock_pipeline):
    sections = [
        {"id": "sec_1", "title": "Introdução", "content": "Texto de introdução ao conteúdo.", "page_range": [1, 2]}
    ]
    chunks = mock_pipeline.phase0_ingest_and_vectorize(sections)
    assert chunks == 5
    mock_pipeline.vector_store.add_document_chunks.assert_called_once_with("test_doc", sections)


def test_phase1_conceptual_model(mock_pipeline):
    sample_json_response = """
    {
      "modules": [
        {
          "id": "mod_1",
          "title": "Introdução à Programação",
          "summary": "Módulo inicial",
          "concepts": [
            {
              "id": "c_1",
              "name": "Variáveis",
              "description": "Espaço de memória",
              "relationships": [
                {
                  "source_concept_id": "c_1",
                  "target_concept_id": "c_2",
                  "relation_type": "part_of",
                  "description": "Variável é parte do programa"
                }
              ]
            }
          ]
        }
      ],
      "relationships": []
    }
    """
    with patch("app.pipelines.educom_rag_pipeline.call_llm", return_value=sample_json_response):
        cm = mock_pipeline.phase1_generate_conceptual_model("Texto da apostila...")
        assert isinstance(cm, ConceptualModel)
        assert len(cm.modules) == 1
        assert cm.modules[0].concepts[0].name == "Variáveis"
        assert len(cm.relationships) == 1


def test_phase2_instructional_model(mock_pipeline):
    sample_cdt_response = """
    {
      "information_items": [
        {
          "category": "fact",
          "title": "Definição de Variável",
          "content": "Uma variável armazena dados em memória durante a execução.",
          "order": 1
        }
      ],
      "instructional_elements": [
        {
          "category": "explanatory",
          "title": "Exemplo Prático",
          "content": "Exemplo: x = 10 atribui 10 à variável x."
        }
      ]
    }
    """
    sample_quiz_response = """
    {
      "quizzes": [
        {
          "question": "O que é uma variável?",
          "type": "multiple_choice",
          "options": ["A) Um espaço em memória", "B) Um comando de parada", "C) Um loop", "D) Um erro"],
          "correct_answer": "A) Um espaço em memória",
          "justification": "Variáveis alocam valores na memória RAM."
        }
      ]
    }
    """
    sample_mc_json = """
    {
      "modules": [
        {
          "id": "mod_1",
          "title": "Módulo 1",
          "summary": "Resumo",
          "concepts": [
            {"id": "c_1", "name": "Variáveis", "description": "Definição", "relationships": []}
          ]
        }
      ],
      "relationships": []
    }
    """
    with patch("app.pipelines.educom_rag_pipeline.call_llm", side_effect=[sample_mc_json, sample_cdt_response, sample_quiz_response]):
        cm = mock_pipeline.phase1_generate_conceptual_model("Texto...")
        im = mock_pipeline.phase2_generate_instructional_model(cm)
        assert isinstance(im, InstructionalModel)
        assert len(im.modules) == 1
        assert len(im.modules[0].information_items) == 1
        assert im.modules[0].information_items[0].category == CDTCategory.FACT
        assessments = [e for e in im.modules[0].instructional_elements if e.category == InstructionalCategory.ASSESSMENT]
        assert len(assessments) == 1
        assert len(assessments[0].quizzes) == 1
        assert assessments[0].quizzes[0].correct_answer == "A) Um espaço em memória"


def test_educom_rag_pipeline_end_to_end(sample_pdf_path, tmp_path):
    """
    Testa a execução de ponta a ponta do EducomRAGPipeline gerando o JSON PIM.
    """
    output_json = str(tmp_path / "output_pim.json")
    pipeline = EducomRAGPipeline()

    pim_doc = pipeline.run(
        pdf_path=sample_pdf_path,
        domain_name="Tecnologias Educacionais",
        output_json_path=output_json,
        structured_layout=False,
    )

    # 1. Validação Estrutural e de Tipos Pydantic (Camada 2 do TCC)
    assert isinstance(pim_doc, EducomPIMDocument)
    assert pim_doc.metadata.structured is True
    assert "total_tokens" in pim_doc.metadata.token_usage
    assert "llm_calls" in pim_doc.metadata.token_usage

    # 2. Validação do Modelo Conceitual (Fase 1 do TCC)
    conceptual = pim_doc.conceptual_model
    assert conceptual.domain.domain_id == "d_01"
    assert conceptual.domain.name_domain == "Tecnologias Educacionais"
    assert len(conceptual.modules) > 0
    assert len(conceptual.relationships) > 0

    valid_rel_types = {"part-of", "type-of", "implies", "uses"}
    for rel in conceptual.relationships:
        assert rel.type in valid_rel_types
        assert rel.source.startswith("c_")
        assert rel.target.startswith("c_")

    # 3. Validação do Modelo Instrucional e CDT de Merrill (Fase 2 do TCC)
    instructional = pim_doc.instructional_model
    assert len(instructional.cdt_cards) > 0
    valid_cdt_categories = {"concept", "fact", "procedure", "principle"}
    for card in instructional.cdt_cards:
        assert card.category in valid_cdt_categories
        assert card.title
        assert card.content

    # 4. Validação do Mecanismo de Ancoragem Textual e ground_quote
    assert len(instructional.quizzes) > 0
    for q in instructional.quizzes:
        assert q.question
        assert q.correct_answer in ["A", "B", "C", "D"]
        assert len(q.options) >= 4
        assert "Baseia-se diretamente no documento:" in q.justification
        assert q.ground_quote is not None
        assert len(q.ground_quote) <= 180

    # 5. Validação da persistência do arquivo JSON PIM
    assert os.path.exists(output_json)
    with open(output_json, "r", encoding="utf-8") as f:
        data = f.read()
        assert "metadata" in data
        assert "conceptual_model" in data
        assert "instructional_model" in data


def test_convert_document_to_pim_interoperability():
    """
    Testa a interoperabilidade e conversão do modelo legado Document para o PIM EDUCOM-ML.
    """
    sec = Section(
        id="sec_0",
        title="Introdução e M-Learning",
        summary="A tecnologia móvel apoia o processo de ensino e aprendizagem.",
        concepts=[Concept(id="c_0", name="Tecnologia móvel", definition="Uso de dispositivos portáteis.")],
        mobile_cards=[MobileCard(title="Tecnologia Móvel", content="Dispositivos móveis no ensino.")],
        quizzes=[Quiz(
            question="Qual a definição de tecnologia móvel?",
            options=["A) Dispositivos no ensino", "B) Dispositivos fixos"],
            correct_answer="A",
            justification="Baseia-se diretamente no documento: \"Uso de tecnologia móvel no ensino.\"",
            ground_quote="Uso de tecnologia móvel no ensino."
        )],
    )

    doc = Document(
        document_id="doc_test",
        title="tecnologias_educacionais.pdf",
        metadata={"token_usage": {"total_tokens": 13570, "llm_calls": 15}, "rag_chunks_created": 190},
        sections=[sec]
    )

    pim = convert_document_to_pim(doc)
    assert isinstance(pim, EducomPIMDocument)
    assert pim.metadata.rag_chunks_created == 190
    assert pim.conceptual_model.domain.name_domain == "Tecnologias Educacionais"
    assert len(pim.instructional_model.cdt_cards) >= 1
    assert len(pim.instructional_model.quizzes) >= 1
    assert "Baseia-se diretamente no documento:" in pim.instructional_model.quizzes[0].justification


def test_api_pim_endpoint(sample_pdf_path):
    """
    Testa o endpoint /ingest/pim da API FastAPI retornando o PIM JSON.
    """
    client = TestClient(app)
    with open(sample_pdf_path, "rb") as f:
        files = {"file": ("sample.pdf", f, "application/pdf")}
        resp = client.post("/ingest/pim", files=files)
        assert resp.status_code == 200
        data = resp.json()

        assert "metadata" in data
        assert "conceptual_model" in data
        assert "instructional_model" in data
        assert data["metadata"]["structured"] is True
        assert len(data["conceptual_model"]["modules"]) > 0
        assert len(data["instructional_model"]["cdt_cards"]) > 0
