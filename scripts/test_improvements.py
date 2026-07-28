import sys
import os

# Adiciona a raiz ao path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.agent_memory import get_relevant_learnings, build_learning_prompt_injection
from app.pipelines.web_enrichment import fetch_web_enrichment
from app.db.database import SessionLocal, init_db
from app.db.models import AgentLearning

def test_memory_vector_search():
    print("--- Testando Busca Vetorial na Memória do Agente ---")
    init_db()
    db = SessionLocal()
    
    # Inserir lição de teste
    test_lesson = "[QUIZ] Para textos sobre Inteligência Artificial e redes neurais, crie perguntas focadas nos hiperparâmetros."
    learning = AgentLearning(
        category="quiz",
        lesson=test_lesson,
        score=0.8,
        source="teste"
    )
    db.add(learning)
    db.commit()
    
    # Buscar lição usando um texto conceitualmente próximo (sem usar exatamente as mesmas palavras)
    sample_text = "Esta seção aborda o treinamento de modelos de deep learning e ajustes de learning rate e épocas."
    results = get_relevant_learnings(db, context_text=sample_text, top_k=2)
    
    print(f"Texto da Seção: '{sample_text}'")
    print(f"Lições Recuperadas ({len(results)}):")
    for r in results:
        print(f" - {r}")
        
    assert len(results) > 0, "Deveria recuperar a lição relevante via similaridade semântica!"
    
    # Testar formatação da injeção
    injection = build_learning_prompt_injection(results)
    print("\nBloco de Injeção no Prompt:")
    print(injection)
    assert "DIRECTIVES APRENDIDAS" in injection
    
    # Limpeza
    db.delete(learning)
    db.commit()
    db.close()
    print("[OK] Teste de Memoria Vetorial passou com sucesso!\n")

def test_web_enrichment_similarity():
    print("--- Testando Filtragem Semantica no Enriquecimento Web ---")
    section_text = "Redes Neurais Convolucionais (CNNs) sao amplamente utilizadas para visao computacional e reconhecimento de imagem."
    
    # Busca com filtro semantico
    res = fetch_web_enrichment("convolutional neural networks", section_text=section_text, min_similarity=0.25)
    print("Resultado para busca relevante:")
    print(res)
    
    if res:
        print(f"Score de Similaridade: {res.get('similarity_score')}")
        assert res.get("similarity_score", 0) >= 0.25, "Similaridade deveria ser acima do limiar!"
    
    print("[OK] Teste de Enriquecimento Web passou com sucesso!\n")

def test_clean_ocr_figures():
    print("--- Testando Estruturacao de Figuras e Limpeza de OCR ---")
    from app.pipelines.pdf_ingest import clean_ocr_text

    raw_input = (
        "QUADRADO Verificamos\n\n"
        "y y Para 1 = 2 = = , o nosso exemplo, temos o seguinte gráfico:\n\n"
        "tg x x 1 2 Figura 8 – Gráfico da função 4.2 VARIAÇÃO LINEAR "
        "O comprimento C de uma mola é função da massa M pendurada em sua extremidade (figura 9a)."
    )

    cleaned = clean_ocr_text(raw_input)
    print("Texto Processado:")
    print(cleaned)

    assert "[Figura 8: Gráfico da função]" in cleaned or "[Figura 8" in cleaned, "Deveria ter estruturado a Figura 8 em um bloco contextual!"
    assert "(ver Figura 9a)" in cleaned, "Deveria ter estruturado a referência (figura 9a)!"
    print("[OK] Teste de Estruturacao de Figuras passou com sucesso!\n")

if __name__ == "__main__":
    try:
        test_memory_vector_search()
        test_web_enrichment_similarity()
        test_clean_ocr_figures()
        print(">>> TODOS OS TESTES PASSARAM COM SUCESSO! <<<")
    except Exception as e:
        print(f"[ERRO] Erro nos testes: {e}")
        sys.exit(1)
