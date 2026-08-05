from typing import Optional, List, Dict, Any
from enum import Enum
from pydantic import BaseModel


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    filter_metadata: Optional[Dict[str, Any]] = None
    strategy: Optional[str] = None  # dense | dense_rerank | hybrid


class SearchResult(BaseModel):
    content: str
    score: float
    document_id: Optional[int] = None
    document_name: Optional[str] = None
    category_name: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]


class RetrievalStrategyEnum(str, Enum):
    dense = "dense"
    dense_rerank = "dense_rerank"
    hybrid = "hybrid"


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    stream: bool = False


class ChatResponse(BaseModel):
    answer: str
    sources: List[SearchResult] = []
    session_id: str
    model: Optional[str] = None
    chat_history_id: Optional[int] = None


class ChatMessage(BaseModel):
    role: str  # user / assistant
    content: str
    sources: Optional[List[SearchResult]] = None
    chat_history_id: Optional[int] = None


class ChatSession(BaseModel):
    session_id: str
    messages: List[ChatMessage]
