import os
import pytest
from app.db.vector_store import VectorStoreManager
from app.pipelines.educom_rag_pipeline import EducomRAGPipeline

def test_hybrid_ranking_promotes_target_section():
    vs = VectorStoreManager(persist_dir="./test_chroma_tmp")
    sections = [
        {"id": "sec_prefacio", "title": "PREFÁCIO", "content": "Os problemas são estudos de casos mais elaborados... soluções para alguns problemas"},
        {"id": "sec_problemas", "title": "Problemas", "content": "Comparação entre tempos de execução para cada função f(n)..."},
        {"id": "sec_exercicios", "title": "Exercícios", "content": "Cite um exemplo real que exija ordenação..."},
        {"id": "sec_contratacao", "title": "O PROBLEMA DA CONTRATAÇÃO", "content": "Porém, as técnicas analíticas usadas são idênticas. Entrevistar tem um custo baixo, digamos ci, enquanto contratar é caro e custa ch. Se m for o número de pessoas contratadas, o custo total associado a esse algoritmo é O(cin + chm). O problema da contratação on-line modela a frequência com que atualizamos nossa noção."},
    ]
    vs.add_document_chunks("doc_test_h", sections)
    results = vs.search("o que se fala sobre o problema da contratação on-line?", top_k=3)
    
    assert len(results) > 0
    # Top 1 MUST be O PROBLEMA DA CONTRATAÇÃO due to hybrid ranking
    top_title = results[0]["metadata"]["section_title"]
    assert top_title == "O PROBLEMA DA CONTRATAÇÃO"

def test_academic_tutor_generates_educational_answer():
    vs = VectorStoreManager(persist_dir="./test_chroma_tmp")
    sections = [
        {"id": "sec_contratacao", "title": "O PROBLEMA DA CONTRATAÇÃO", "content": "Entrevistar tem um custo baixo ci, contratar tem custo elevado ch. O custo total é O(cin + chm)."},
    ]
    vs.add_document_chunks("doc_test_q", sections)
    pipeline = EducomRAGPipeline()
    pipeline.vector_store = vs

    res = pipeline.answer_query("o que se fala sobre o problema da contratação on-line?", doc_id="doc_test_q", top_k=3)
    
    assert "Processamento concluido" not in res["answer"]
    assert "Síntese Conceitual" in res["answer"] or "contratação" in res["answer"].lower()
    assert len(res["sources"]) > 0
