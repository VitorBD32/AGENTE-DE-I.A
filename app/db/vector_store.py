import logging
import os
import re
from typing import List, Dict, Any, Optional, Tuple
from app.db.embeddings import embed_batch, embed_text
import json
import numpy as np

logger = logging.getLogger(__name__)

try:
    import chromadb
    _has_chromadb = True
except ImportError:
    _has_chromadb = False


def _extract_query_keywords(query: str) -> Tuple[List[str], List[str]]:
    """
    Extrai palavras-chave da pergunta separando termos altamente discriminativos
    (tamanho >= 4 e fora de stopwords) de termos gerais.
    """
    stopwords = {
        "qual", "quais", "quem", "como", "onde", "quando", "quanto", "quantos", "porque",
        "por que", "sobre", "fala", "dizer", "discutir", "explica", "livro", "texto",
        "documento", "pagina", "capitulo", "secao", "para", "com", "uma", "uns", "umas",
        "pelo", "pela", "pelos", "pelas", "este", "esta", "estes", "estas", "esse", "essa",
        "esses", "essas", "aquele", "aquela", "aqueles", "aquelas", "isto", "isso", "aquilo",
        "cada", "todo", "toda", "todos", "todas", "outro", "outra", "outros", "outras",
        "mais", "menos", "muito", "muita", "muitos", "muitas", "pouco", "pouca", "dar",
        "the", "and", "for", "with", "that", "this", "from", "about", "what", "which",
    }
    cleaned = re.sub(r'[^\w\s-]', ' ', query.lower())
    raw_tokens = [t.strip("-") for t in cleaned.split() if len(t.strip("-")) >= 3]
    tokens = [t for t in raw_tokens if t not in stopwords]

    high_value = [t for t in tokens if len(t) >= 4 and t not in {"problema", "caso", "estudo", "exemplo"}]
    if not high_value:
        high_value = tokens

    return high_value, tokens


def _calculate_hybrid_boost(
    query_raw: str,
    high_value_keywords: List[str],
    all_keywords: List[str],
    section_title: str,
    chunk_text: str
) -> float:
    """
    Calcula bônus de relevância léxica (Hybrid Lexical Reranking):
    1. Correspondência do título da seção com termos específicos (+0.18)
    2. Correspondência exata de frase/expressão contínua (+0.12)
    3. Frequência e presença de termos-chave raros no corpo do texto (+0.05 por termo único)
    """
    boost = 0.0
    title_lower = (section_title or "").lower()
    text_lower = (chunk_text or "").lower()

    # 1. Correspondência no Título da Seção (sinal primário de relevância temática)
    matched_title_hv = [k for k in high_value_keywords if k in title_lower]
    if matched_title_hv:
        boost += 0.18 + min(0.06, 0.03 * (len(matched_title_hv) - 1))
    elif any(k in title_lower for k in all_keywords):
        boost += 0.06

    # 2. Correspondência de frase contínua ou bigrama da pergunta
    query_clean = query_raw.lower()
    clean_words = [w for w in query_clean.split() if len(w) >= 3 and w not in {"qual", "o", "a", "que", "se", "de", "do", "da"}]
    for phrase_len in (3, 2):
        for i in range(len(clean_words) - phrase_len + 1):
            phrase = " ".join(clean_words[i:i + phrase_len])
            if len(phrase) >= 7 and (phrase in text_lower or phrase in title_lower):
                boost += 0.12
                break

    # 3. Presença de palavras-chave raras no texto
    matched_text_hv = set(k for k in high_value_keywords if k in text_lower)
    boost += min(0.15, 0.05 * len(matched_text_hv))

    return boost


class VectorStoreManager:
    """Gerencia armazenamento e busca de vetores com ChromaDB e fallback em memória."""

    def __init__(self, persist_dir: str = "./chroma_db"):
        self.persist_dir = persist_dir
        self.use_chroma = _has_chromadb
        self._in_memory_store: List[Dict[str, Any]] = []

        if self.use_chroma:
            try:
                os.makedirs(persist_dir, exist_ok=True)
                self.client = chromadb.PersistentClient(path=persist_dir)
                self.collection = self.client.get_or_create_collection(
                    name="educacao_docs",
                    metadata={"hnsw:space": "cosine"}
                )
            except Exception as exc:
                logger.warning("Falha ao inicializar ChromaDB em '%s': %s. Usando store em memória.", persist_dir, exc)
                self.use_chroma = False

    def add_document_chunks(
        self,
        doc_id: str,
        sections: List[Dict[str, Any]],
        chunk_size: int = 180,
        chunk_overlap: int = 40,
    ) -> int:
        """
        Adiciona seções de um documento ao banco vetorizado.
        Usa janela deslizante com sobreposição (overlap) para manter a continuidade semântica
        e ancora o título da seção no corpo do chunk para maximizar a similaridade vetorial.
        """
        chunks_data = []
        texts = []
        metadatas = []
        ids = []

        for section in sections:
            section_id = section.get("id", "unknown")
            title = section.get("title", "").strip()
            content = section.get("processed_content") or section.get("content", "")
            page_range = section.get("page_range", [])

            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', content) if s.strip()]
            if not sentences:
                if content.strip():
                    sentences = [content.strip()]
                else:
                    continue

            current_chunk_sents = []
            current_word_count = 0

            for sent in sentences:
                sent_words = len(sent.split())

                if current_word_count + sent_words > chunk_size and current_chunk_sents:
                    raw_body = " ".join(current_chunk_sents)
                    chunk_text = f"[{title}] {raw_body}" if title and not raw_body.startswith(f"[{title}]") else raw_body
                    chunk_id = f"{doc_id}_{section_id}_chunk_{len(chunks_data)}"
                    chunk_meta = {
                        "doc_id": str(doc_id),
                        "section_id": str(section_id),
                        "section_title": str(title) if title else "",
                        "page_range": json.dumps(page_range) if page_range else "",
                    }
                    chunks_data.append({"id": chunk_id, "text": chunk_text, "metadata": chunk_meta})
                    texts.append(chunk_text)
                    metadatas.append(chunk_meta)
                    ids.append(chunk_id)

                    # Janela de sobreposição (overlap) com sentenças anteriores
                    overlap_sents = []
                    overlap_count = 0
                    for prev_sent in reversed(current_chunk_sents):
                        prev_w = len(prev_sent.split())
                        if overlap_count + prev_w <= chunk_overlap:
                            overlap_sents.insert(0, prev_sent)
                            overlap_count += prev_w
                        else:
                            break

                    current_chunk_sents = overlap_sents
                    current_word_count = overlap_count

                current_chunk_sents.append(sent)
                current_word_count += sent_words

            if current_chunk_sents:
                raw_body = " ".join(current_chunk_sents)
                chunk_text = f"[{title}] {raw_body}" if title and not raw_body.startswith(f"[{title}]") else raw_body
                chunk_id = f"{doc_id}_{section_id}_chunk_{len(chunks_data)}"
                chunk_meta = {
                    "doc_id": str(doc_id),
                    "section_id": str(section_id),
                    "section_title": str(title) if title else "",
                    "page_range": json.dumps(page_range) if page_range else "",
                }
                chunks_data.append({"id": chunk_id, "text": chunk_text, "metadata": chunk_meta})
                texts.append(chunk_text)
                metadatas.append(chunk_meta)
                ids.append(chunk_id)

        if texts:
            embeddings = embed_batch(texts)
            if self.use_chroma:
                try:
                    emb_list = embeddings.tolist() if hasattr(embeddings, 'tolist') else embeddings
                    if hasattr(self.collection, 'upsert'):
                        self.collection.upsert(
                            ids=ids,
                            embeddings=emb_list,
                            documents=texts,
                            metadatas=metadatas
                        )
                    else:
                        self.collection.add(
                            ids=ids,
                            embeddings=emb_list,
                            documents=texts,
                            metadatas=metadatas
                        )
                except Exception as exc:
                    logger.warning("Falha ao persistir chunks no ChromaDB (usando store em memória): %s", exc)

            # Manter também na store em memória (ou como fallback)
            for idx, cid in enumerate(ids):
                emb = embeddings[idx] if idx < len(embeddings) else None
                self._in_memory_store.append({
                    "id": cid,
                    "text": texts[idx],
                    "metadata": metadatas[idx],
                    "embedding": emb,
                })

        return len(chunks_data)

    def search(
        self,
        query: Optional[str] = None,
        top_k: int = 5,
        doc_id_filter: Optional[str] = None,
        min_similarity: float = 0.3,
        distance_threshold: Optional[float] = None,
        query_text: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Busca semântica híbrida no banco vetorizado combinando similaridade de cosseno
        com re-ranking léxico baseado no título das seções e palavras-chave da consulta.
        Aceita tanto `query` quanto o alias `query_text` (Código 4.1 do TCC).
        """
        query = query if query is not None else (query_text or "")
        threshold = min_similarity if distance_threshold is None else distance_threshold
        query_embedding = embed_text(query)
        high_val_keywords, all_keywords = _extract_query_keywords(query)

        # 1. Busca via ChromaDB com Re-ranking (mesma escala cosseno [-1, 1] do fallback)
        if self.use_chroma:
            try:
                where_filter = None
                if doc_id_filter:
                    where_filter = {"doc_id": {"$eq": doc_id_filter}}

                # Buscar pool expandido de candidatos para permitir re-ranking híbrido
                candidate_pool_size = max(top_k * 4, 30)
                results = self.collection.query(
                    query_embeddings=[query_embedding.tolist() if hasattr(query_embedding, 'tolist') else query_embedding],
                    n_results=candidate_pool_size,
                    where=where_filter,
                    include=["documents", "metadatas", "distances"]
                )

                candidates = []
                if results and results.get("ids") and len(results["ids"]) > 0:
                    for i, cid in enumerate(results["ids"][0]):
                        distance = float(results["distances"][0][i])
                        # Em hnsw:space="cosine", distance = 1 - cosine_similarity
                        raw_sim = max(-1.0, min(1.0, 1.0 - distance))
                        meta = results["metadatas"][0][i] if results.get("metadatas") else {}
                        text = results["documents"][0][i]
                        sec_title = meta.get("section_title", "")

                        boost = _calculate_hybrid_boost(
                            query_raw=query,
                            high_value_keywords=high_val_keywords,
                            all_keywords=all_keywords,
                            section_title=sec_title,
                            chunk_text=text
                        )
                        final_sim = min(0.995, raw_sim + boost)

                        if raw_sim >= threshold or final_sim >= (threshold + 0.1):
                            candidates.append({
                                "id": cid,
                                "text": text,
                                "similarity": round(final_sim, 3),
                                "raw_similarity": round(raw_sim, 3),
                                "metadata": meta,
                            })

                    candidates.sort(key=lambda x: x["similarity"], reverse=True)
                    return candidates[:top_k]
            except Exception as exc:
                logger.warning("Erro na consulta ao ChromaDB; alternando para busca em memória: %s", exc)

        # 2. Fallback de busca em memória via similaridade de cosseno com re-ranking híbrido
        raw_candidates = self._in_memory_store
        if doc_id_filter:
            raw_candidates = [c for c in raw_candidates if c.get("metadata", {}).get("doc_id") == doc_id_filter]

        if not raw_candidates:
            return []

        def cos_sim(a, b):
            a_vec = np.array(a)
            b_vec = np.array(b)
            norm = (np.linalg.norm(a_vec) * np.linalg.norm(b_vec)) + 1e-12
            return float(np.dot(a_vec, b_vec) / norm)

        scored = []
        for item in raw_candidates:
            emb = item.get("embedding")
            if emb is not None:
                raw_sim = cos_sim(query_embedding, emb)
                sec_title = item.get("metadata", {}).get("section_title", "")
                text = item.get("text", "")

                boost = _calculate_hybrid_boost(
                    query_raw=query,
                    high_value_keywords=high_val_keywords,
                    all_keywords=all_keywords,
                    section_title=sec_title,
                    chunk_text=text
                )
                final_sim = min(0.995, raw_sim + boost)

                if raw_sim >= threshold or final_sim >= (threshold + 0.1):
                    scored.append({
                        "id": item["id"],
                        "text": text,
                        "similarity": round(final_sim, 3),
                        "raw_similarity": round(raw_sim, 3),
                        "metadata": item["metadata"]
                    })

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:top_k]

    def delete_document(self, doc_id: str):
        if self.use_chroma:
            try:
                self.collection.delete(where={"doc_id": {"$eq": doc_id}})
            except Exception as exc:
                logger.warning("Falha ao remover doc_id='%s' do ChromaDB: %s", doc_id, exc)
        self._in_memory_store = [c for c in self._in_memory_store if c.get("metadata", {}).get("doc_id") != doc_id]


_vector_stores: Dict[str, VectorStoreManager] = {}


def get_vector_store(persist_dir: str = "./chroma_db") -> VectorStoreManager:
    norm_dir = os.path.abspath(persist_dir)
    if norm_dir not in _vector_stores:
        _vector_stores[norm_dir] = VectorStoreManager(persist_dir=persist_dir)
    return _vector_stores[norm_dir]
