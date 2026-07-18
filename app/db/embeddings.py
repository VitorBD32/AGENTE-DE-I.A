import os
from typing import List, Tuple
import numpy as np

# Lazy load para evitar overhead em startup
_embed_model = None

def get_embed_model():
    """Carrega modelo de embeddings sob demanda."""
    global _embed_model
    if _embed_model is None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        # O DefaultEmbeddingFunction usa ONNX (all-MiniLM-L6-v2), muito mais leve e dispensa o PyTorch/Torch!
        _embed_model = DefaultEmbeddingFunction()
    return _embed_model

def embed_text(text: str) -> np.ndarray:
    """Gera embedding para um texto."""
    model = get_embed_model()
    return np.array(model([text])[0])

def embed_batch(texts: List[str]) -> List[np.ndarray]:
    """Gera embeddings para múltiplos textos (mais eficiente)."""
    model = get_embed_model()
    # DefaultEmbeddingFunction accepts a list of texts and returns a list of embeddings
    embeddings = model(texts)
    return [np.array(e) for e in embeddings]

def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Calcula similaridade cosseno entre dois vetores."""
    norm_a = vec_a / (np.linalg.norm(vec_a) + 1e-10)
    norm_b = vec_b / (np.linalg.norm(vec_b) + 1e-10)
    return float(np.dot(norm_a, norm_b))