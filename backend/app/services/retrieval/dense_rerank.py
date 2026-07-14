"""Dense retrieval followed by a reranker."""
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument
from langchain_community.vectorstores import Chroma

from app.core.config import settings
from app.services.retrieval.base import RetrievalStrategy
from app.services.retrieval.dense import DenseRetrieval
from app.services.retrieval.reranker import BaseReranker, get_reranker


class DenseWithRerankRetrieval(RetrievalStrategy):
    """Two-stage retrieval: dense candidate pool then reranker."""

    name = "dense_rerank"

    def __init__(
        self,
        vectorstore: Chroma,
        reranker: Optional[BaseReranker] = None,
        candidate_k: Optional[int] = None,
        rerank_k: Optional[int] = None,
    ):
        self.vectorstore = vectorstore
        self.dense = DenseRetrieval(vectorstore)
        self.reranker = reranker or get_reranker()
        self.candidate_k = candidate_k or settings.RETRIEVAL_DENSE_CANDIDATES
        self.rerank_k = rerank_k or settings.RERANKER_TOP_K

    def search(
        self,
        query: str,
        top_k: int,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Tuple[LCDocument, float]]:
        candidates = self.dense.search(
            query,
            top_k=min(self.candidate_k, max(top_k, self.candidate_k)),
            filter_metadata=filter_metadata,
        )
        if not candidates:
            return []

        docs = [doc for doc, _ in candidates]
        reranked = self.reranker.rerank(query, docs, top_k=min(self.rerank_k, top_k))
        return reranked[:top_k]
