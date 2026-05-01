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