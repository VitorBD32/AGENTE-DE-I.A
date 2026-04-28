# RAG: Retrieval-Augmented Generation com Banco de Vetores

## 1. Visão Geral

**RAG (Retrieval-Augmented Generation)** é uma técnica que combina busca semântica com geração de texto. Ao invés de limitar o modelo a apenas o contexto imediato, RAG permite que o agente busque informações relevantes de uma base de dados vetorizada.

### Benefício para EDUCOM.ML:

Atualmente, ao gerar questões ou resumos, o agente processa apenas a seção isolada. Com RAG:
- **Professor pergunta**: "Crie uma questão que compare conceitos de Física com Química"
- **Sistema RAG**: Busca a seção de Física + contextos relacionados em Química → **contexto rico** → melhor pergunta

## 2. Arquitetura RAG Proposta

```
┌────────────────────────────────────────────────────────────┐
│                    PDF Upload                              │
└─────────────────────┬──────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────────────────────┐
│          Extração e Segmentação (existing)                 │
│   - extract_text_from_pdf()                                │
│   - segment_text()                                         │
└─────────────────────┬──────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────────────────────┐
│        Geração de Embeddings (novo passo)                  │
│   - sentence-transformers (all-MiniLM-L6-v2)             │
│   - Chunk cada seção em sentenças                          │
│   - Gera embedding vetorial 384-dim                        │
└─────────────────────┬──────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────────────────────┐
│   Banco de Vetores (ChromaDB / FAISS / Qdrant)            │
│   - Armazena: ID, texto, embedding, metadata              │
│   - Indexado para busca rápida por similaridade            │
└─────────────────────┬──────────────────────────────────────┘
                      ▼
┌────────────────────────────────────────────────────────────┐
│              Busca Semântica + Geração                      │
│   - Query do usuário (ou conceito-chave) → embedding      │
│   - Top-K textos similares (ex: 3-5 melhores matches)    │
│   - Concatena contexto + prompt → LLM                     │
│   - Resultado: questão enriquecida, resposta fundamentada │
└────────────────────────────────────────────────────────────┘
```

## 3. Instalação e Configuração

### 3.1 Instalar Dependências

```bash
pip install chromadb sentence-transformers
# ou para FAISS (mais performático em produção):
# pip install faiss-cpu  # ou faiss-gpu se tiver NVIDIA
```

### 3.2 Estrutura de Diretórios

```
app/
├── db/
│   ├── vector_store.py          # Gerenciador ChromaDB/FAISS
│   ├── embeddings.py            # Funções de embedding
│   └── ...
└── ...
```

## 4. Implementação: Banco de Vetores com ChromaDB

### 4.1 Gerenciador de Embeddings

Crie `app/db/embeddings.py`:

```python
import os
from typing import List, Tuple
import numpy as np

# Lazy load para evitar overhead em startup
_embed_model = None

def get_embed_model():
    """Carrega modelo de embeddings sob demanda."""
    global _embed_model
    if _embed_model is None:
        from sentence_transformers import SentenceTransformer
        model_name = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        _embed_model = SentenceTransformer(model_name)
    return _embed_model

def embed_text(text: str) -> np.ndarray:
    """Gera embedding para um texto."""
    model = get_embed_model()
    return model.encode(text, convert_to_numpy=True)

def embed_batch(texts: List[str]) -> List[np.ndarray]:
    """Gera embeddings para múltiplos textos (mais eficiente)."""
    model = get_embed_model()
    return model.encode(texts, convert_to_numpy=True, batch_size=32)

def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Calcula similaridade cosseno entre dois vetores."""
    norm_a = vec_a / (np.linalg.norm(vec_a) + 1e-10)
    norm_b = vec_b / (np.linalg.norm(vec_b) + 1e-10)
    return float(np.dot(norm_a, norm_b))
```

### 4.2 Gerenciador do Banco de Vetores

Crie `app/db/vector_store.py`:

```python
import chromadb
import os
import re
from typing import List, Dict, Any
from app.db.embeddings import embed_batch, embed_text
import json

class VectorStoreManager:
    """Gerencia armazenamento e busca de vetores com ChromaDB."""
    
    def __init__(self, persist_dir: str = "./chroma_db"):
        self.persist_dir = persist_dir
        os.makedirs(persist_dir, exist_ok=True)
        
        # Cliente persistente (armazena dados em disco)
        self.client = chromadb.PersistentClient(path=persist_dir)
        
        # Coleção padrão para PDFs
        self.collection = self.client.get_or_create_collection(
            name="educacao_docs",
            metadata={"hnsw:space": "cosine"}  # Busca por cosseno
        )
    
    def add_document_chunks(
        self,
        doc_id: str,
        sections: List[Dict[str, Any]]
    ) -> int:
        """
        Adiciona seções de um documento ao banco vetorizado.
        
        Args:
            doc_id: ID do documento
            sections: Lista de dicts com {id, title, content, page_range}
        
        Returns:
            Número de chunks adicionados
        """
        chunks_data = []
        texts = []
        metadatas = []
        ids = []
        
        for section in sections:
            section_id = section.get("id", "unknown")
            title = section.get("title", "")
            content = section.get("processed_content") or section.get("content", "")
            page_range = section.get("page_range", [])
            
            # Quebrar em sentenças para chunks menores
            sentences = re.split(r'(?<=[.!?])\s+', content)
            
            # Agrupar sentenças em chunks de ~256 tokens
            current_chunk = []
            current_length = 0
            
            for sent in sentences:
                sent_length = len(sent.split())
                if current_length + sent_length > 50:  # ~256 tokens
                    if current_chunk:
                        chunk_text = " ".join(current_chunk)
                        chunk_id = f"{doc_id}_{section_id}_chunk_{len(chunks_data)}"
                        
                        chunks_data.append({
                            "id": chunk_id,
                            "text": chunk_text,
                            "metadata": {
                                "doc_id": doc_id,
                                "section_id": section_id,
                                "section_title": title,
                                "page_range": json.dumps(page_range) if page_range else None,
                            }
                        })
                        
                        texts.append(chunk_text)
                        metadatas.append(chunks_data[-1]["metadata"])
                        ids.append(chunk_id)
                        
                        current_chunk = []
                        current_length = 0
                
                current_chunk.append(sent)
                current_length += sent_length
            
            # Adicionar último chunk
            if current_chunk:
                chunk_text = " ".join(current_chunk)
                chunk_id = f"{doc_id}_{section_id}_chunk_{len(chunks_data)}"
                
                chunks_data.append({
                    "id": chunk_id,
                    "text": chunk_text,
                    "metadata": {
                        "doc_id": doc_id,
                        "section_id": section_id,
                        "section_title": title,
                        "page_range": json.dumps(page_range) if page_range else None,
                    }
                })
                
                texts.append(chunk_text)
                metadatas.append(chunks_data[-1]["metadata"])
                ids.append(chunk_id)
        
        # Gerar embeddings e adicionar ao ChromaDB
        if texts:
            embeddings = embed_batch(texts)
            self.collection.add(
                ids=ids,
                embeddings=embeddings.tolist() if hasattr(embeddings, 'tolist') else embeddings,
                documents=texts,
                metadatas=metadatas
            )
        
        return len(chunks_data)
    
    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_id_filter: str = None,
        distance_threshold: float = 0.3
    ) -> List[Dict[str, Any]]:
        """
        Busca semântica no banco vetorizado.
        
        Args:
            query: Texto da consulta
            top_k: Número de resultados
            doc_id_filter: Filtrar por doc_id (opcional)
            distance_threshold: Similaridade mínima (0-1)
        
        Returns:
            Lista de matches com score e metadata
        """
        # Gerar embedding da query
        query_embedding = embed_text(query)
        
        # Preparar filtro (se especificado)
        where_filter = None
        if doc_id_filter:
            where_filter = {"doc_id": {"$eq": doc_id_filter}}
        
        # Buscar no ChromaDB
        results = self.collection.query(
            query_embeddings=[query_embedding.tolist()],
            n_results=top_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"]
        )
        
        # Processar resultados
        matches = []
        if results and results["ids"] and len(results["ids"]) > 0:
            for i, doc_id in enumerate(results["ids"][0]):
                # ChromaDB retorna distance (Euclidean), converter para similaridade
                distance = results["distances"][0][i]
                similarity = 1 / (1 + distance)  # Converter para [0, 1]
                
                if similarity >= distance_threshold:
                    matches.append({
                        "id": doc_id,
                        "text": results["documents"][0][i],
                        "similarity": round(similarity, 3),
                        "metadata": results["metadatas"][0][i] if results["metadatas"] else {}
                    })
        
        return matches
    
    def delete_document(self, doc_id: str):
        """Remove todos os chunks de um documento."""
        self.collection.delete(
            where={"doc_id": {"$eq": doc_id}}
        )

# Singleton global
_vector_store = None

def get_vector_store() -> VectorStoreManager:
    """Obter instância do vector store."""
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStoreManager()
    return _vector_store
```

## 5. Integração com Pipeline NLP

Atualize `app/pipelines/nlp_pipeline.py`:

```python
from app.db.vector_store import get_vector_store

def generate_structured_questions_with_rag(
    section_text: str,
    section_id: str = None,
    doc_id: str = None,
    use_rag: bool = True
) -> List[dict]:
    """
    Gera questões com contexto enriquecido via RAG.
    
    Se use_rag=True, busca contexto semântico de seções relacionadas.
    """
    truncated_text = truncate_text(section_text, max_chars=2000)
    concepts = extract_concepts(section_text, top_k=4, fast=True)
    
    # RAG: Buscar contexto relacionado
    rag_context = ""
    if use_rag and doc_id:
        vector_store = get_vector_store()
        # Buscar seções relacionadas aos conceitos
        for concept in concepts:
            matches = vector_store.search(
                query=concept,
                top_k=2,
                doc_id_filter=doc_id,
                distance_threshold=0.2
            )
            for match in matches:
                if match["text"] != truncated_text:  # Evitar duplicar texto atual
                    rag_context += f"\n[Contexto relacionado] {match['text'][:200]}"
    
    # Prompt enriquecido com contexto RAG
    base_prompt = (
        "Gere perguntas de avaliação em português baseadas no texto fornecido. "
        "Retorne APENAS JSON válido com esta estrutura exata:\n"
        '{"questions": [\n'
        '  {"question": "pergunta completa", "type": "multiple_choice", "options": ["A) ...", ...], "correct_answer": "A", "justification": "..."},\n'
        '  {"question": "pergunta dissertativa", "type": "essay", "correct_answer": "resposta", "justification": "..."}\n'
        ']}\n\n'
        "Requisitos:\n"
        "- 4 perguntas de múltipla escolha (4 alternativas cada, uma correta)\n"
        "- 2 perguntas dissertativas\n"
        "- Foque nos conceitos principais do texto\n"
        f"- Conceitos-chave: {', '.join(concepts)}\n"
    )
    
    if rag_context:
        base_prompt += f"\nContexto relacionado de outras seções:\n{rag_context}\n"
    
    base_prompt += f"\nTexto principal:\n{truncated_text}"
    
    prompt = base_prompt
    
    mm = get_model_manager()
    parsed = None
    working_prompt = prompt
    
    for attempt in range(2):
        prompt_hash = hashlib.md5(working_prompt.encode()).hexdigest()
        cached = _llm_cache_get(prompt_hash)
        if cached is not None:
            raw = cached
        else:
            raw = mm.generate(working_prompt, max_tokens=800)
            _llm_cache_set(prompt_hash, raw)
        
        parsed = extract_first_json_object(raw)
        if isinstance(parsed, dict) and 'questions' in parsed and isinstance(parsed.get('questions'), list):
            if len(parsed.get('questions', [])) >= 2:
                break
        
        if attempt == 0:
            working_prompt = (
                "ATENÇÃO: Sua resposta anterior não era JSON válido. "
                "Responda APENAS com JSON válido, sem markdown e sem texto adicional.\n\n"
                + prompt
            )
    
    # ... resto da lógica de processamento (igual ao original) ...
    return validated_questions
```

## 6. Integração com Processor

Atualize `app/core/processor.py`:

```python
from app.db.vector_store import get_vector_store

def process_pdf_to_document(
    pdf_path: str,
    *,
    structured: bool = False,
    fast: bool = False,
    grouped: bool = False,
    no_llm: bool = False,
    enable_rag: bool = True,  # Novo parâmetro
) -> Document:
    pipeline_start = time.perf_counter()
    
    # ... código de extração e segmentação existente ...
    
    doc = Document(
        document_id=f'doc_{abs(hash(pdf_path)) % 100000}',
        title=os.path.basename(pdf_path),
        source_file=pdf_path,
        metadata={...},
        sections=sections,
    )
    
    # Armazenar no banco vetorizado para RAG
    if enable_rag:
        try:
            vector_store = get_vector_store()
            sections_data = [
                {
                    "id": s.id,
                    "title": s.title,
                    "content": s.summary or "",
                    "processed_content": s.summary,
                    "page_range": s.page_range
                }
                for s in doc.sections
            ]
            num_chunks = vector_store.add_document_chunks(doc.document_id, sections_data)
            doc.metadata["rag_chunks_created"] = num_chunks
        except Exception as e:
            logger.warning(f"Erro ao indexar para RAG: {e}")
    
    record_time("pipeline_total", time.perf_counter() - pipeline_start)
    return doc
```

## 7. Consultas Úteis no ChromaDB

```python
# No seu terminal Python ou script:
from app.db.vector_store import get_vector_store

vs = get_vector_store()

# Buscar por conceito
results = vs.search("conceito de fotossíntese", top_k=3)
for r in results:
    print(f"Score: {r['similarity']} | Seção: {r['metadata']['section_title']}")
    print(f"Texto: {r['text'][:100]}...\n")

# Buscar em documento específico
results = vs.search("algoritmos", top_k=5, doc_id_filter="doc_12345")

# Remover documento do índice
vs.delete_document("doc_12345")
```

## 8. Métricas de Qualidade RAG

Para medir a efetividade do RAG, você pode:

### 8.1 Relevância (Precision@K)

```python
def calculate_precision_at_k(relevant_ids: set, retrieved_ids: List[str], k: int = 5):
    """Calcula quantos dos top-K resultados são relevantes."""
    relevant_in_k = len(set(retrieved_ids[:k]) & relevant_ids)
    return relevant_in_k / min(k, len(relevant_ids))
```

### 8.2 NDCG (Normalized Discounted Cumulative Gain)

```python
def calculate_ndcg(relevance_scores: List[float]) -> float:
    """Calcula NDCG para ranqueamento."""
    dcg = sum(rel / np.log2(i + 2) for i, rel in enumerate(relevance_scores))
    ideal_dcg = sum(1 / np.log2(i + 2) for i in range(len(relevance_scores)))
    return dcg / ideal_dcg if ideal_dcg > 0 else 0
```

## 9. Exemplo Prático: Query Crossdomínio

```bash
# Cenário: Professor ensina Física e História simultaneamente

# 1. Upload de dois PDFs
curl -X POST "http://localhost:8000/api/ingest/upload" \
  -F "file=@Fisica_Mecanica.pdf"

curl -X POST "http://localhost:8000/api/ingest/upload" \
  -F "file=@Historia_Renascimento.pdf"

# 2. API com RAG customizado
POST /api/questions/semantic-search
{
  "query": "Como o método científico revolucionou tanto a Física como o pensamento histórico?",
  "top_k": 5,
  "use_rag": true
}

# Resposta: Sistema busca contexto em AMBOS os documentos,
# gera resposta sinérgica
```

---

## Próximos Passos: Agente Multimodal

Com RAG implementado, o próximo passo é integrar **visão computacional**:
- Usar GPT-4o ou Claude para descrever imagens/gráficos
- Incluir descrições textuais no banco vetorizado
- Permitir buscas como: "Encontre gráficos sobre crescimento populacional"

---

## Referências

- **ChromaDB Docs**: https://docs.trychroma.com/
- **Sentence Transformers**: https://www.sbert.net/
- **FAISS**: https://github.com/facebookresearch/faiss
- **RAG Paper (Lewis et al.)**: https://arxiv.org/abs/2005.11401
