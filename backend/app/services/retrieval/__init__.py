"""Pluggable retrieval strategies for the RAG pipeline."""
from app.services.retrieval.base import RetrievalStrategy
from app.services.retrieval.bm25 import BM25Retrieval
from app.services.retrieval.dense import DenseRetrieval
from app.services.retrieval.dense_rerank import DenseWithRerankRetrieval
from app.services.retrieval.hybrid import HybridRetrieval
from app.services.retrieval.reranker import (
    BaseReranker,
    CrossEncoderReranker,
    LLMReranker,
    NoOpReranker,
    get_reranker,
)
from app.services.retrieval.registry import build, get_strategy_names, register

__all__ = [
    "RetrievalStrategy",
    "BM25Retrieval",
    "DenseRetrieval",
    "DenseWithRerankRetrieval",
    "HybridRetrieval",
    "BaseReranker",
    "CrossEncoderReranker",
    "LLMReranker",
    "NoOpReranker",
    "get_reranker",
    "build",
    "get_strategy_names",
    "register",
]
