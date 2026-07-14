"""Information retrieval metrics for RAG evaluation."""
from typing import Dict, List


def _ensure_k(k: int, max_k: int) -> int:
    return min(k, max_k)


def recall_at_k(relevant: set, retrieved: List[str], k: int) -> float:
    """Recall@K: proportion of relevant documents retrieved in top K."""
    if not relevant:
        return 0.0
    retrieved_k = set(retrieved[:k])
    return len(relevant & retrieved_k) / len(relevant)


def precision_at_k(relevant: set, retrieved: List[str], k: int) -> float:
    """Precision@K: proportion of retrieved top K documents that are relevant."""
    if k <= 0:
        return 0.0
    retrieved_k = set(retrieved[:k])
    return len(relevant & retrieved_k) / k


def dcg_at_k(relevant: set, retrieved: List[str], k: int) -> float:
    """Discounted Cumulative Gain at K."""
    score = 0.0
    for i, doc_id in enumerate(retrieved[:k], start=1):
        rel = 1.0 if doc_id in relevant else 0.0
        score += rel / (1 + i)  # log2(1 + i) simplified
    return score


def idcg_at_k(num_relevant: int, k: int) -> float:
    """Ideal DCG at K."""
    score = 0.0
    for i in range(1, min(num_relevant, k) + 1):
        score += 1.0 / (1 + i)
    return score


def ndcg_at_k(relevant: set, retrieved: List[str], k: int) -> float:
    """Normalized DCG at K."""
    dcg = dcg_at_k(relevant, retrieved, k)
    ideal = idcg_at_k(len(relevant), k)
    if ideal == 0.0:
        return 0.0
    return dcg / ideal


def mrr(relevant: set, retrieved: List[str]) -> float:
    """Mean Reciprocal Rank: 1 / rank of first relevant document."""
    for i, doc_id in enumerate(retrieved, start=1):
        if doc_id in relevant:
            return 1.0 / i
    return 0.0


def compute_metrics(
    relevant_sets: List[set],
    retrieved_lists: List[List[str]],
    k_values: List[int],
) -> Dict[int, Dict[str, float]]:
    """Compute Recall/Precision/NDCG for a list of K values.

    Returns:
        Dict mapping K -> {"recall": float, "precision": float, "ndcg": float}
    """
    results: Dict[int, Dict[str, float]] = {}
    for k in k_values:
        recalls = [recall_at_k(rel, ret, k) for rel, ret in zip(relevant_sets, retrieved_lists)]
        precisions = [precision_at_k(rel, ret, k) for rel, ret in zip(relevant_sets, retrieved_lists)]
        ndcgs = [ndcg_at_k(rel, ret, k) for rel, ret in zip(relevant_sets, retrieved_lists)]
        results[k] = {
            "recall": sum(recalls) / len(recalls) if recalls else 0.0,
            "precision": sum(precisions) / len(precisions) if precisions else 0.0,
            "ndcg": sum(ndcgs) / len(ndcgs) if ndcgs else 0.0,
        }
    return results
