"""API request/response schemas for RAG evaluation endpoints."""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class RAGEvalDatasetCreate(BaseModel):
    name: str
    description: Optional[str] = None
    document_ids: List[int]
    queries: List[Dict[str, Any]]
    version: str = "1.0"


class RAGEvalDatasetOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    document_ids: List[int]
    query_count: int
    version: str
    created_at: Optional[str] = None


class RAGEvalDatasetList(BaseModel):
    total: int
    items: List[RAGEvalDatasetOut]


class RAGEvalRunRequest(BaseModel):
    strategies: List[str] = ["dense", "dense_rerank", "hybrid"]
    k_values: List[int] = [1, 3, 5, 10]
    include_raw: bool = False


class RAGEvalMetricsOut(BaseModel):
    strategy: str
    recall_at_k: Dict[str, float]
    precision_at_k: Dict[str, float]
    ndcg_at_k: Dict[str, float]
    mrr: float
    mean_latency_ms: float
    query_count: int


class RAGEvalRunOut(BaseModel):
    id: int
    dataset_id: int
    name: Optional[str] = None
    strategies: List[str]
    k_values: List[int]
    metrics: List[RAGEvalMetricsOut]
    status: str
    error_message: Optional[str] = None
    created_at: Optional[str] = None


class RAGEvalRunList(BaseModel):
    total: int
    items: List[RAGEvalRunOut]
