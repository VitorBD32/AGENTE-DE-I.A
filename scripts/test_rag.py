import os
from dotenv import load_dotenv

load_dotenv()

print("Testando o pipeline RAG...")

try:
    import chromadb
    print("✅ ChromaDB importado com sucesso!")
except ImportError as e:
    print("❌ Falha ao importar ChromaDB:", e)

try:
    from sentence_transformers import SentenceTransformer
    print("✅ SentenceTransformers importado com sucesso!")
except ImportError as e:
    print("❌ Falha ao importar SentenceTransformers:", e)

try:
    from app.db.vector_store import get_vector_store
    vs = get_vector_store()
    print("✅ VectorStore inicializado com sucesso!")
    
    # Teste de inserção rápida
    doc_id = "test_doc_123"
    sections = [
        {"id": "sec1", "title": "Introdução", "content": "O RAG é uma técnica que combina busca semântica com LLM.", "page_range": [1, 1]}
    ]
    vs.add_document_chunks(doc_id, sections)
    print("✅ Documento de teste inserido com sucesso!")
    
    # Teste de busca
    results = vs.search("O que é RAG?", top_k=1)
    if results:
        print("✅ Busca semântica funcionou! Resultado encontrado:")
        print(f"   - Texto: {results[0]['text']}")
        print(f"   - Similaridade: {results[0]['similarity']}")
    else:
        print("❌ Busca semântica não retornou resultados.")
        
    # Limpeza
    vs.delete_document(doc_id)
    print("✅ Documento de teste removido.")
    
except Exception as e:
    print("❌ Ocorreu um erro durante o teste do VectorStore:", e)
