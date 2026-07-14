"""Score fusion helpers for hybrid retrieval."""
from typing import Dict, List, Tuple

from langchain.schema import Document as LCDocument


def reciprocal_rank_fusion(
    ranked_lists: List[List[Tuple[LCDocument, float]]],
    k: int = 60,
) -> List[Tuple[LCDocument, float]]:
    """Merge multiple ranked lists using Reciprocal Rank Fusion (RRF).

    Each list is expected to be sorted by score descending. Documents are keyed
    by their page_content; if multiple chunks have identical content their scores
    are summed.
    """
    scores: Dict[str, float] = {}
    content_to_doc: Dict[str, LCDocument] = {}

    for ranked in ranked_lists:
        for rank, (doc, _) in enumerate(ranked):
            key = doc.page_content
            content_to_doc[key] = doc
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)

    fused = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return [(content_to_doc[key], score) for key, score in fused]


def weighted_linear_fusion(
    ranked_lists: List[List[Tuple[LCDocument, float]]],
    weights: List[float],
) -> List[Tuple[LCDocument, float]]:
    """Merge ranked lists using normalized weighted scores.

    For each list, min-max normalize scores to [0, 1] and then combine with the
    provided weights. Weights are assumed to sum to 1 but will be normalized.
    """
    if not ranked_lists or not weights or len(ranked_lists) != len(weights):
        return []

    normalized_lists: List[Dict[str, float]] = []
    content_to_doc: Dict[str, LCDocument] = {}

    for ranked in ranked_lists:
        if not ranked:
            normalized_lists.append({})
            continue
        scores = [score for _, score in ranked]
        min_s, max_s = min(scores), max(scores)
        norm: Dict[str, float] = {}
        for doc, score in ranked:
            key = doc.page_content
            content_to_doc[key] = doc
            if max_s > min_s:
                norm[key] = (score - min_s) / (max_s - min_s)
            else:
                norm[key] = 1.0
        normalized_lists.append(norm)

    total_weight = sum(weights)
    final_scores: Dict[str, float] = {}
    for norm, weight in zip(normalized_lists, weights):
        w = weight / total_weight
        for key, score in norm.items():
            final_scores[key] = final_scores.get(key, 0.0) + score * w

    fused = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)
    return [(content_to_doc[key], score) for key, score in fused]
