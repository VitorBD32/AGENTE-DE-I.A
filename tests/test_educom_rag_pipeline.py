import pytest
from unittest.mock import MagicMock, patch
from app.pipelines.educom_rag_pipeline import EducomRAGPipeline
from app.models.schema import ConceptualModel, InstructionalModel, CDTCategory, InstructionalCategory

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
    
    # Criar MC de entrada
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
        # Deve conter elemento de avaliação com quiz
        assessments = [e for e in im.modules[0].instructional_elements if e.category == InstructionalCategory.ASSESSMENT]
        assert len(assessments) == 1
        assert len(assessments[0].quizzes) == 1
        assert assessments[0].quizzes[0].correct_answer == "A) Um espaço em memória"
