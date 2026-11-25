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
from pydantic import ValidationError
from app.pipelines.educom_rag_pipeline import (
    EducomRAGPipeline,
    convert_document_to_pim,
    _compute_file_doc_id,
    _truncate_at_word_boundary,
)
from app.pipelines.nlp_pipeline import segment_text_from_blocks
from app.models.model_manager import ModelManager
from app.db.vector_store import VectorStoreManager
from app.models.schema import (
    EducomPIMDocument,
    Document,
    Section,
    Concept,
    ConceptItem,
    ConceptRelationship,
    RelationshipType,
    MobileCard,
    Quiz,
    ConceptualModel,
    InstructionalModel,
    CDTCategory,
    InstructionalCategory,
)
from fastapi.testclient import TestClient
from app.api import app

AUTH_HEADERS = {"X-API-Key": os.getenv("API_KEY", "dev-secret-key")}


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
    # Formato canônico retornado por INSTRUCTIONAL_CDT_PROMPT (Código 4.2 do TCC)
    sample_cdt_response = """
    {
      "category": "fact",
      "title": "Definição de Variável",
      "content": "Uma variável armazena dados em memória durante a execução.",
      "explanatory": "Exemplo: x = 10 atribui 10 à variável x.",
      "exploratory": "Como o tipo da variável afeta o uso de memória?"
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
        explanations = [e for e in im.modules[0].instructional_elements if e.category == InstructionalCategory.EXPLANATORY]
        assert len(explanations) == 1
        assessments = [e for e in im.modules[0].instructional_elements if e.category == InstructionalCategory.ASSESSMENT]
        assert len(assessments) == 1
        assert len(assessments[0].quizzes) == 1
        assert assessments[0].quizzes[0].correct_answer == "A) Um espaço em memória"


def test_educom_rag_pipeline_end_to_end(sample_pdf_path, tmp_path):
    """
    Testa a execução de ponta a ponta do EducomRAGPipeline gerando o JSON PIM.
    """
    output_json = str(tmp_path / "output_pim.json")
    pipeline = EducomRAGPipeline(persist_dir=str(tmp_path / "chroma"))

    pim_doc = pipeline.run(
        pdf_path=sample_pdf_path,
        domain_name="Tecnologias Educacionais",
        output_json_path=output_json,
        structured_layout=False,
    )

    # 1. Validação Estrutural e de Tipos Pydantic (Fase 3 / Capítulo 4 do TCC)
    assert isinstance(pim_doc, EducomPIMDocument)
    assert pim_doc.metadata.structured is True
    assert pim_doc.metadata.llm_backend
    assert pim_doc.metadata.embedding_model == "all-MiniLM-L6-v2"
    assert "total_tokens" in pim_doc.metadata.token_usage
    assert "llm_calls" in pim_doc.metadata.token_usage
    assert pim_doc.metadata.audit_stats["structural_pydantic_valid"] is True
    assert "audit_sample_rate" not in pim_doc.metadata.audit_stats

    # 2. Validação do Modelo Conceitual (Fase 1 do TCC)
    conceptual = pim_doc.conceptual_model
    assert conceptual.domain.domain_id == "d_01"
    assert conceptual.domain.name_domain == "Tecnologias Educacionais"
    assert len(conceptual.modules) > 0
    assert len(conceptual.relationships) > 0

    valid_rel_types = {"part-of", "type-of", "implies", "uses"}
    for rel in conceptual.relationships:
        assert rel.type in valid_rel_types
        assert rel.relation_type != RelationshipType.ASSOCIATED_WITH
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
        assert len(q.ground_quote) <= 220

    # 5. Validação da persistência do arquivo JSON PIM
    assert os.path.exists(output_json)
    with open(output_json, "r", encoding="utf-8") as f:
        data = f.read()
        assert "metadata" in data
        assert "conceptual_model" in data
        assert "instructional_model" in data


def test_convert_document_to_pim_interoperability():
    """
    Testa a interoperabilidade e conversão do modelo legado Document para o PIM EDUCOM-ML
    sem uso de valores mágicos hardcoded nos metadados.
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
        metadata={"token_usage": {"total_tokens": 420, "llm_calls": 3}, "rag_chunks_created": 12},
        sections=[sec]
    )

    pim = convert_document_to_pim(doc)
    assert isinstance(pim, EducomPIMDocument)
    assert pim.metadata.rag_chunks_created == 12
    assert pim.metadata.token_usage["total_tokens"] == 420
    assert pim.metadata.token_usage["llm_calls"] == 3
    assert pim.conceptual_model.domain.name_domain == "Tecnologias Educacionais"
    assert len(pim.instructional_model.cdt_cards) >= 1
    assert len(pim.instructional_model.quizzes) >= 1
    assert "Baseia-se diretamente no documento:" in pim.instructional_model.quizzes[0].justification

    # Quando metadados não existem, deve assumir 0 (nunca constantes mágicas como 13570/190)
    empty_doc = Document(document_id="doc_empty", title="vazio.pdf", metadata={}, sections=[sec])
    empty_pim = convert_document_to_pim(empty_doc)
    assert empty_pim.metadata.token_usage["total_tokens"] == 0
    assert empty_pim.metadata.token_usage["llm_calls"] == 0
    assert empty_pim.metadata.rag_chunks_created == 0


def test_api_pim_requires_auth(sample_pdf_path):
    """Garante que o endpoint /ingest/pim exige X-API-Key válida."""
    client = TestClient(app)
    with open(sample_pdf_path, "rb") as f:
        files = {"file": ("sample.pdf", f, "application/pdf")}
        resp_missing = client.post("/ingest/pim", files=files)
        assert resp_missing.status_code in (401, 403)

    with open(sample_pdf_path, "rb") as f:
        files = {"file": ("sample.pdf", f, "application/pdf")}
        resp_invalid = client.post(
            "/ingest/pim",
            files=files,
            headers={"X-API-Key": "chave-invalida"},
        )
        assert resp_invalid.status_code == 403


def test_api_pim_endpoint(sample_pdf_path):
    """
    Testa o endpoint /ingest/pim da API FastAPI retornando o PIM JSON autenticado.
    """
    client = TestClient(app)
    with open(sample_pdf_path, "rb") as f:
        files = {"file": ("sample.pdf", f, "application/pdf")}
        resp = client.post("/ingest/pim", files=files, headers=AUTH_HEADERS)
        assert resp.status_code == 200
        data = resp.json()

        assert "metadata" in data
        assert "conceptual_model" in data
        assert "instructional_model" in data
        assert data["metadata"]["structured"] is True
        assert len(data["conceptual_model"]["modules"]) > 0
        assert len(data["instructional_model"]["cdt_cards"]) > 0


def test_verify_quote_in_text_discards_ungrounded_llm_quizzes(mock_pipeline):
    """
    Item C1: Citações inexistentes no documento-fonte devem retornar None e
    fazer o gerador descartar questões alucinadas do LLM.
    """
    context = "A aprendizagem móvel amplia o acesso ao conteúdo didático em diferentes tempos e espaços."
    assert mock_pipeline._verify_quote_in_text("trecho completamente inventado pelo modelo", context, context) is None

    valid_quote = "amplia o acesso ao conteúdo didático"
    assert mock_pipeline._verify_quote_in_text(valid_quote, context, context) == valid_quote

    # Mock LLM devolvendo 1 questão alucinada (descartada) e 1 questão literalmente ancorada (aceita)
    llm_payload = """
    {
      "quizzes": [
        {
          "question": "Questão alucinada sobre Marte?",
          "options": ["A) Marte", "B) Lua", "C) Sol", "D) Terra"],
          "correct_answer": "A",
          "ground_quote": "Os foguetes colonizaram Marte em 1990."
        },
        {
          "question": "O que a aprendizagem móvel amplia segundo o texto?",
          "options": ["A) O acesso ao conteúdo didático", "B) Apenas provas presenciais", "C) Custos de papel", "D) Nenhuma das anteriores"],
          "correct_answer": "A",
          "ground_quote": "amplia o acesso ao conteúdo didático em diferentes tempos e espaços"
        }
      ]
    }
    """
    mock_pipeline.audit_exact_matches = 0
    mock_pipeline.audit_rejected_quotes = 0
    mock_pipeline.audit_llm_quizzes_evaluated = 0
    mock_pipeline.audit_extractive_fallback_quizzes = 0

    with patch.object(mock_pipeline.model_manager, "generate_with_usage", return_value={"text": llm_payload, "tokens_in": 50, "tokens_out": 40, "backend": "mock_llm"}):
        quizzes = mock_pipeline._generate_grounded_quizzes("sec_0", context, context)

    assert len(quizzes) == 1
    assert "aprendizagem móvel" in quizzes[0].question.lower()
    assert mock_pipeline.audit_rejected_quotes == 1
    assert mock_pipeline.audit_exact_matches == 1
    assert mock_pipeline.audit_llm_quizzes_evaluated == 2
    assert quizzes[0].correct_answer in ["A", "B", "C", "D"]


def test_concept_relationship_type_conversion_and_strict_schema():
    """Itens C8 e C9: Valida conversão de type='part-of' e tipagem estrita sem Any."""
    rel = ConceptRelationship(source="c_0", target="c_1", type="part-of")
    assert rel.source_concept_id == "c_0"
    assert rel.target_concept_id == "c_1"
    assert rel.relation_type == RelationshipType.PART_OF

    with pytest.raises(ValidationError):
        ConceptualModel(relationships=["relacao_invalida"])  # type: ignore

    with pytest.raises(ValidationError):
        InstructionalModel(quizzes=[12345])  # type: ignore


def test_extract_concept_relationships_word_boundaries(mock_pipeline):
    """
    Item C5: Palavras como 'causa' ou 'usuário' não devem disparar relação global 'uses';
    co-ocorrência na mesma sentença deve inferir a relação correta com delimitadores \\b.
    """
    concepts = [
        ConceptItem(id="c_0", name="Aprendizagem Móvel"),
        ConceptItem(id="c_1", name="RAG"),
        ConceptItem(id="c_2", name="Alucinação"),
    ]
    text_with_substrings = (
        "O usuário relata a causa do problema na pausa do sistema. "
        "A Aprendizagem Móvel utiliza RAG no módulo de ensino. "
        "A ausência de RAG implica maior risco de Alucinação."
    )
    rels = mock_pipeline._extract_concept_relationships(concepts, text_with_substrings)
    edge_map = {(r.source, r.target): r.type for r in rels}
    assert edge_map.get(("c_0", "c_1")) == "uses"
    assert edge_map.get(("c_1", "c_2")) == "implies"


def test_doc_id_is_deterministic(sample_pdf_path):
    """Item C6: _compute_file_doc_id deve ser determinístico via SHA-256."""
    id1 = _compute_file_doc_id(sample_pdf_path, page_range=(1, 3))
    id2 = _compute_file_doc_id(sample_pdf_path, page_range=(1, 3))
    assert id1 == id2
    assert id1.startswith("doc_")
    assert id1.endswith("_p1_3")


def test_vector_store_min_similarity_and_cleanup(tmp_path):
    """Item C11: Verifica parâmetro min_similarity e remoção por doc_id."""
    vs = VectorStoreManager(persist_dir=str(tmp_path / "chroma_unit"))
    chunks_added = vs.add_document_chunks(
        "doc_u1",
        [{"id": "sec_0", "title": "RAG", "content": "Arquitetura RAG reduz alucinações com busca vetorial."}],
    )
    assert chunks_added == 1
    hits = vs.search("busca vetorial RAG", top_k=2, doc_id_filter="doc_u1", min_similarity=0.1)
    assert len(hits) == 1
    vs.delete_document("doc_u1")
    assert vs.search("busca vetorial RAG", top_k=2, doc_id_filter="doc_u1", min_similarity=0.1) == []


def test_model_manager_strict_mode_and_clean_fallback(monkeypatch):
    """Item C12: Modo estrito falha explicitamente sem LLM e fallback não vaza texto de contratação."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("USE_OLLAMA", "false")

    strict_mm = ModelManager(gguf_path=None, strict_llm=True)
    with pytest.raises(RuntimeError):
        strict_mm.generate("Teste sem provedor")

    offline_mm = ModelManager(gguf_path=None, strict_llm=False)
    tutor_prompt = (
        "=== CONTEXTO DO DOCUMENTO ===\n"
        "[Seção/Capítulo: Intro]\nPython usa tipagem dinâmica.\n"
        "=== PERGUNTA DO ESTUDANTE ===\nComo funciona tipagem em Python?\n"
        "=== RESPOSTA DIDÁTICA DO TUTOR ==="
    )
    ans = offline_mm.generate(tutor_prompt, max_tokens=200)
    assert "custo de inspeção/entrevista" not in ans
    assert "contratação" not in ans


def test_truncate_at_word_boundary_preserves_words_and_dehyphenates():
    """Garante truncamento em fronteira de palavra sem reticências e sem corte no meio da palavra."""
    source = (
        "A transposição didática preserva a coerência epistemo-\n"
        "lógica e organiza conceitos estruturados para dispositivos móveis."
    )
    truncated = _truncate_at_word_boundary(source, max_chars=75)
    assert "epistemológica" in truncated
    assert not truncated.endswith("...")
    assert not truncated.endswith("estruturad")
    assert len(truncated) <= 75


def test_layout_and_term_filter_skip_headers_and_captions(mock_pipeline):
    """Cabeçalhos correntes e legendas de figuras devem ser filtrados da segmentação e busca de sentenças."""
    pages = [
        {
            "page_number": 21,
            "blocks": [
                {"text": "Capítulo 3. METODOLOGIA DA PESQUISA 21", "type": "header", "fontsize": 10},
                {"text": "[Figura 2: Ciclo metodológico da Design Science Research]", "type": "paragraph", "fontsize": 10},
                {"text": "O método orienta a construção do artefato com base em Design Science Research e rigor técnico.", "type": "paragraph", "fontsize": 11},
            ],
        }
    ]
    sections = segment_text_from_blocks(pages)
    assert len(sections) == 1
    assert "Capítulo 3. METODOLOGIA" not in sections[0]["title"]
    assert "Figura 2" not in sections[0]["content"]

    raw_text = (
        "[Figura 2: Ciclo metodológico da Design Science Research]\n"
        "O método adota Design Science Research para validar a arquitetura computacional."
    )
    anchor = mock_pipeline._find_sentence_for_term("Design Science Research", raw_text)
    assert "Figura 2" not in anchor
    assert "arquitetura computacional" in anchor


def test_model_manager_gemini_rest_usage_metadata(monkeypatch):
    """Valida leitura de usageMetadata real na API REST v1beta para gemini-3.5-flash-lite."""
    monkeypatch.setenv("GOOGLE_GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("USE_OLLAMA", "false")
    mm = ModelManager(gguf_path=None, strict_llm=True)

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "raciocínio interno...", "thought": True},
                        {"text": '{"ok": true}'},
                    ]
                }
            }
        ],
        "usageMetadata": {"promptTokenCount": 312, "candidatesTokenCount": 48},
    }

    with patch("app.models.model_manager.requests.post", return_value=mock_resp) as mock_post:
        result = mm.generate_with_usage("Retorne JSON de teste", max_tokens=150)

    assert result["text"] == '{"ok": true}'
    assert result["tokens_in"] == 312
    assert result["tokens_out"] == 48
    assert result["total_tokens"] == 360
    assert result["backend"] == "gemini/gemini-3.5-flash-lite"
    called_headers = mock_post.call_args.kwargs.get("headers", {})
    assert called_headers.get("x-goog-api-key") == "fake-test-key"
    assert "fake-test-key" not in mock_post.call_args.args[0]


def test_pipeline_force_extractive_separates_counters(sample_pdf_path, tmp_path):
    """Modo force_extractive registra llm_calls_succeeded=0 e execution_mode=extractive_offline."""
    pipeline = EducomRAGPipeline(persist_dir=str(tmp_path / "chroma_extractive"))
    pim_doc = pipeline.run(
        pdf_path=sample_pdf_path,
        domain_name="Teste Offline",
        force_extractive=True,
    )
    meta = pim_doc.metadata
    assert meta.execution_mode == "extractive_offline"
    assert meta.llm_backend == "sintetizador_extrativo_offline"
    assert meta.token_usage["llm_calls_succeeded"] == 0
    assert meta.token_usage["extractive_fallback_calls"] > 0
    assert meta.pipeline_config["chunk_size"] == 180
    assert meta.pipeline_config["chunk_overlap"] == 40
    assert meta.pipeline_config["min_similarity"] == 0.35
