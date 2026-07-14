"""Strategy registry for building retrieval strategies from settings."""
from typing import Any, Callable, Dict, Optional

from langchain_community.vectorstores import Chroma

from app.core.config import Settings, settings
from app.core.logging import LOGGER as logger
from app.services.retrieval.base import RetrievalStrategy
from app.services.retrieval.dense import DenseRetrieval
from app.services.retrieval.dense_rerank import DenseWithRerankRetrieval
from app.services.retrieval.hybrid import HybridRetrieval
from app.services.retrieval.reranker import BaseReranker


StrategyFactory = Callable[..., RetrievalStrategy]

_REGISTRY: Dict[str, StrategyFactory] = {
    "dense": DenseRetrieval,
    "dense_rerank": DenseWithRerankRetrieval,
    "hybrid": HybridRetrieval,
}


def register(name: str, factory: StrategyFactory) -> None:
    """Register a custom retrieval strategy."""
    _REGISTRY[name] = factory


def get_strategy_names() -> list[str]:
    return list(_REGISTRY.keys())


def build(
    name: Optional[str],
    vectorstore: Chroma,
    embeddings: Optional[Any] = None,
    config: Optional[Settings] = None,
    reranker: Optional[BaseReranker] = None,
) -> RetrievalStrategy:
    """Build a retrieval strategy by name. Falls back to dense on unknown names."""
    config = config or settings
    strategy_name = (name or config.RETRIEVAL_STRATEGY).lower()

    if strategy_name not in _REGISTRY:
        logger.warning(
            f"[StrategyRegistry] unknown strategy '{strategy_name}', "
            f"falling back to 'dense'. Available: {list(_REGISTRY.keys())}"
        )
        strategy_name = "dense"

    factory = _REGISTRY[strategy_name]
    if strategy_name == "dense":
        return factory(vectorstore)
    return factory(vectorstore, reranker=reranker)
