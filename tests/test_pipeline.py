import pytest
from app.pipelines.nlp_pipeline import segment_text, extract_concepts, summarize_section
from app.models.model_manager import ModelManager

SAMPLE_TEXT = """
Introdução

Este é um texto de exemplo para testes. Contém conceitos importantes como aprendizado de máquina, redes neurais e classificação.

Outra Seção

Texto adicional com mais termos e detalhes sobre treinamento e avaliação.
"""


def test_segment_text_and_concepts():
    sections = segment_text(SAMPLE_TEXT)
    assert len(sections) >= 2
    concepts = extract_concepts(sections[0]['content'])
    assert isinstance(concepts, list)
    assert len(concepts) > 0


def test_model_manager_fallback_generation():
    # Teste de geração usando o backend fallback (transformers)
    mm = ModelManager(gguf_path=None, hf_model='distilgpt2')
    out = mm.generate("Resuma: Este é um teste.", max_tokens=20)
    assert isinstance(out, str)
    assert len(out) > 0


@pytest.mark.skip(reason="Integração LLM pesada - executável manualmente")
def test_end_to_end_processing():
    # Este teste é marcado como skip por ser pesado/integracional
    pass