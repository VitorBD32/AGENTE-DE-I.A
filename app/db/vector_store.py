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
        
        try:
            import chromadb
            # Cliente persistente (armazena dados em disco)
            self.client = chromadb.PersistentClient(path=persist_dir)
            
            # Coleção padrão para PDFs
            self.collection = self.client.get_or_create_collection(
                name="educacao_docs",
                metadata={"hnsw:space": "cosine"}  # Busca por cosseno
            )
        except ImportError:
            self.client = None
            self.collection = None
    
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
                                "doc_id": str(doc_id),
                                "section_id": str(section_id),
                                "section_title": str(title) if title else "",
                                "page_range": json.dumps(page_range) if page_range else "",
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
                        "doc_id": str(doc_id),
                        "section_id": str(section_id),
                        "section_title": str(title) if title else "",
                        "page_range": json.dumps(page_range) if page_range else "",
                    }
                })
                
                texts.append(chunk_text)
                metadatas.append(chunks_data[-1]["metadata"])
                
                # Validation print to see what is breaking ChromaDB
                for k, v in metadatas[-1].items():
                    if not isinstance(v, (str, int, float, bool)):
                        print(f"⚠️ METADATA INVALIDO: chave={k}, tipo={type(v)}, valor={v}")
                        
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
