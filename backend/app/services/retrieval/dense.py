"""Dense vector retrieval using Chroma similarity search."""
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument
from langchain_community.vectorstores import Chroma

from app.core.logging import LOGGER as logger
from app.services.retrieval.base import RetrievalStrategy


class DenseRetrieval(RetrievalStrategy):
    """Dense retrieval backed by a Chroma vector store.

    Chroma returns L2 or cosine distances (lower = more similar). This strategy
    converts distances to similarity scores in [0, 1] so that higher is better.
    """

    name = "dense"

    def __init__(self, vectorstore: Chroma):
        self.vectorstore = vectorstore

    def search(
        self,
        query: str,
        top_k: int,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Tuple[LCDocument, float]]:
        kwargs: Dict[str, Any] = {"k": top_k}
        if filter_metadata:
            kwargs["filter"] = filter_metadata

        try:
            results = self.vectorstore.similarity_search_with_score(query, **kwargs)
        except Exception as e:
            logger.info(f"[DenseRetrieval] search failed: {e}")
            return []

        # Convert distance to a similarity score. The distance function is collection
        # dependent (L2 or cosine), so we use a monotonic transform that works for both.
        converted: List[Tuple[LCDocument, float]] = []
        for doc, distance in results:
            # Lower distance -> higher score. Clamp to [0, 1].
            score = 1.0 / (1.0 + float(distance))
            converted.append((doc, score))

        return converted
