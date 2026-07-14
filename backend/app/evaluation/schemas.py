"""Pydantic schemas for RAG evaluation datasets and results."""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class EvalChunkReference(BaseModel):
    """Reference to a relevant chunk."""

    chunk_id: Optional[str] = None
    content_substring: Optional[str] = None


class EvalQuery(BaseModel):
    """A single evaluation query with its relevant chunks."""

    query: str
    relevant_chunks: List[EvalChunkReference] = Field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None


class EvalDataset(BaseModel):
    """A complete RAG evaluation dataset."""

    name: str
    version: str = "1.0"
    description: Optional[str] = None
    document_ids: List[int] = Field(default_factory=list)
    queries: List[EvalQuery] = Field(default_factory=list)


class EvalMetrics(BaseModel):
    """Metrics for a single retrieval strategy."""

    strategy: str
    recall_at_k: Dict[int, float]
    precision_at_k: Dict[int, float]
    ndcg_at_k: Dict[int, float]
    mrr: float
    mean_latency_ms: float
    query_count: int


class EvalResult(BaseModel):
    """Full evaluation result including per-query rankings."""

    dataset: EvalDataset
    metrics: List[EvalMetrics]
    per_query_results: Optional[List[Dict[str, Any]]] = None
