"""Base retrieval strategy interface."""
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument


class RetrievalStrategy(ABC):
    """Abstract base class for retrieval strategies.

    All strategies must return a list of (document, score) tuples where a higher
    score indicates a more relevant document. Scores should ideally be in [0, 1]
    but callers should only rely on their relative ordering.
    """

    name: str = "base"

    @abstractmethod
    def search(
        self,
        query: str,
        top_k: int,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Tuple[LCDocument, float]]:
        """Retrieve documents for a query.

        Args:
            query: The search query.
            top_k: Maximum number of results to return.
            filter_metadata: Optional Chroma-style metadata filter.

        Returns:
            List of (document, score) tuples sorted by score descending.
        """
        raise NotImplementedError
