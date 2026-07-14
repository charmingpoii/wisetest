"""Hybrid retrieval: dense + BM25 + optional metadata boost."""
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument
from langchain_community.vectorstores import Chroma

from app.core.config import settings
from app.services.retrieval.base import RetrievalStrategy
from app.services.retrieval.bm25 import BM25Retrieval, tokenize
from app.services.retrieval.dense import DenseRetrieval
from app.services.retrieval.fusion import reciprocal_rank_fusion, weighted_linear_fusion


class HybridRetrieval(RetrievalStrategy):
    """Hybrid retrieval combining dense and BM25 signals.

    Steps:
        1. Dense candidate retrieval.
        2. BM25 candidate retrieval over the same chunk universe.
        3. Optional metadata field boost when query tokens match metadata values.
        4. Score fusion (RRF or weighted linear).
    """

    name = "hybrid"

    def __init__(
        self,
        vectorstore: Chroma,
        candidate_k: Optional[int] = None,
        fusion_method: Optional[str] = None,
        dense_weight: Optional[float] = None,
        bm25_weight: Optional[float] = None,
        metadata_boost_fields: Optional[List[str]] = None,
        rrf_k: Optional[int] = None,
    ):
        self.vectorstore = vectorstore
        self.dense = DenseRetrieval(vectorstore)
        self.bm25 = BM25Retrieval(vectorstore)
        self.candidate_k = candidate_k or settings.RETRIEVAL_DENSE_CANDIDATES
        self.fusion_method = (fusion_method or settings.HYBRID_FUSION_METHOD).lower()
        self.dense_weight = dense_weight if dense_weight is not None else settings.HYBRID_DENSE_WEIGHT
        self.bm25_weight = bm25_weight if bm25_weight is not None else settings.HYBRID_BM25_WEIGHT
        self.metadata_boost_fields = metadata_boost_fields or settings.HYBRID_METADATA_BOOST_FIELDS
        self.rrf_k = rrf_k or settings.HYBRID_RRF_K

    def _metadata_boost(
        self,
        query: str,
        documents: List[LCDocument],
    ) -> List[Tuple[LCDocument, float]]:
        """Give a small boost to documents whose metadata fields match query tokens."""
        if not self.metadata_boost_fields:
            return [(doc, 0.0) for doc in documents]

        query_tokens = set(tokenize(query))
        results: List[Tuple[LCDocument, float]] = []
        for doc in documents:
            boost = 0.0
            for field in self.metadata_boost_fields:
                value = doc.metadata.get(field)
                if not value:
                    continue
                value_text = str(value).lower()
                for token in query_tokens:
                    if token in value_text:
                        boost += 0.05
            results.append((doc, min(boost, 0.3)))
        return results

    def search(
        self,
        query: str,
        top_k: int,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Tuple[LCDocument, float]]:
        dense_results = self.dense.search(
            query,
            top_k=self.candidate_k,
            filter_metadata=filter_metadata,
        )
        bm25_results = self.bm25.search(
            query,
            top_k=self.candidate_k,
            filter_metadata=filter_metadata,
        )

        if not dense_results and not bm25_results:
            return []

        if self.fusion_method == "weighted":
            fused = weighted_linear_fusion(
                [dense_results, bm25_results],
                [self.dense_weight, self.bm25_weight],
            )
        else:
            fused = reciprocal_rank_fusion(
                [dense_results, bm25_results],
                k=self.rrf_k,
            )

        if self.metadata_boost_fields:
            boost_map = {
                doc.page_content: score
                for doc, score in self._metadata_boost(query, [doc for doc, _ in fused])
            }
            boosted = [
                (doc, score + boost_map.get(doc.page_content, 0.0))
                for doc, score in fused
            ]
            fused = sorted(boosted, key=lambda x: x[1], reverse=True)

        return fused[:top_k]
