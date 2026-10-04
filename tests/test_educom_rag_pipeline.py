"""
Testes unitários e de integração para o EducomRAGPipeline.
Validação das 4 camadas descritas no Capítulo 3 do TCC:
1. Ingestão e Cobertura Semântica (Fase 0)
2. Validação Estrutural e de Contrato de Dados (Pydantic / PIM)
3. Validação de Fidelidade e Controle de Alucinações (ground_quote e CDT Merrill)
4. Conformidade do JSON PIM Unificado
"""

import os
import pytest
from app.pipelines.educom_rag_pipeline import EducomRAGPipeline, convert_document_to_pim
from app.models.schema import EducomPIMDocument, Document, Section, Concept, MobileCard, Quiz
from fastapi.testclient import TestClient
from app.api import app


@pytest.fixture
def sample_pdf_path():
    path = "tests/fixtures/sample.pdf"
    assert os.path.exists(path), f"Arquivo de teste não encontrado: {path}"
    return path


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

    # 4. Validação do Mecanismo de Ancoragem Textual e ground_quote (Código 3.3 do TCC)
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
