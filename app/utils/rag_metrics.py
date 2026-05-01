"""
Métricas de Qualidade RAG.
Ref: docs/16-rag-semantic-search.md - Seção 8
"""
from typing import List, Set
import math


def calculate_precision_at_k(relevant_ids: Set[str], retrieved_ids: List[str], k: int = 5) -> float:
    """Calcula quantos dos top-K resultados são relevantes (Precision@K)."""
    if not relevant_ids:
        return 0.0
    relevant_in_k = len(set(retrieved_ids[:k]) & relevant_ids)
    return relevant_in_k / min(k, len(relevant_ids))


def calculate_ndcg(relevance_scores: List[float]) -> float:
    """Calcula NDCG (Normalized Discounted Cumulative Gain) para ranqueamento."""
    if not relevance_scores:
        return 0.0
    dcg = sum(rel / math.log2(i + 2) for i, rel in enumerate(relevance_scores))
    ideal_dcg = sum(1 / math.log2(i + 2) for i in range(len(relevance_scores)))
    return dcg / ideal_dcg if ideal_dcg > 0 else 0.0


def evaluate_rag_results(
    query: str,
    matches: List[dict],
    relevant_ids: Set[str] = None,
    k: int = 5
) -> dict:
    """
    Avalia resultados RAG calculando métricas de qualidade.

    Args:
        query: Consulta realizada
        matches: Lista de matches retornados pelo vector_store.search()
        relevant_ids: Conjunto de IDs relevantes (ground truth), opcional
        k: Top-K para Precision@K

    Returns:
        Dict com métricas calculadas
    """
    if not matches:
        return {"precision_at_k": 0.0, "ndcg": 0.0, "num_results": 0}

    retrieved_ids = [m["id"] for m in matches]
    similarity_scores = [m.get("similarity", 0.0) for m in matches]

    metrics = {
        "query": query,
        "num_results": len(matches),
        "avg_similarity": round(sum(similarity_scores) / len(similarity_scores), 3),
        "max_similarity": round(max(similarity_scores), 3),
        "ndcg": round(calculate_ndcg(similarity_scores), 3),
    }

    if relevant_ids:
        metrics["precision_at_k"] = round(calculate_precision_at_k(relevant_ids, retrieved_ids, k), 3)

    return metrics
