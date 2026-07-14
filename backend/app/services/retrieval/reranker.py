"""Rerankers for second-stage relevance scoring."""
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument

from app.core.config import settings
from app.core.logging import LOGGER as logger


class BaseReranker(ABC):
    """Abstract reranker. Returns documents sorted by relevance score descending."""

    @abstractmethod
    def rerank(
        self,
        query: str,
        documents: List[LCDocument],
        top_k: Optional[int] = None,
    ) -> List[Tuple[LCDocument, float]]:
        raise NotImplementedError


class NoOpReranker(BaseReranker):
    """Pass-through reranker that returns documents unchanged with a neutral score."""

    def rerank(
        self,
        query: str,
        documents: List[LCDocument],
        top_k: Optional[int] = None,
    ) -> List[Tuple[LCDocument, float]]:
        results = [(doc, 0.5) for doc in documents]
        if top_k:
            results = results[:top_k]
        return results


class CrossEncoderReranker(BaseReranker):
    """Cross-encoder reranker using sentence-transformers."""

    def __init__(self, model_name: Optional[str] = None, device: Optional[str] = None):
        self.model_name = model_name or settings.RERANKER_MODEL
        self.device = device
        self._model: Optional[Any] = None

    def _load_model(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as e:
                raise RuntimeError(
                    "sentence-transformers is required for cross-encoder reranker. "
                    "Install it with: pip install sentence-transformers"
                ) from e
            logger.info(f"[CrossEncoderReranker] loading model {self.model_name}")
            kwargs = {}
            if self.device:
                kwargs["device"] = self.device
            self._model = CrossEncoder(self.model_name, **kwargs)
        return self._model

    def rerank(
        self,
        query: str,
        documents: List[LCDocument],
        top_k: Optional[int] = None,
    ) -> List[Tuple[LCDocument, float]]:
        if not documents:
            return []

        model = self._load_model()
        pairs = [(query, doc.page_content) for doc in documents]
        scores = model.predict(pairs)

        results = sorted(
            zip(documents, [float(s) for s in scores]),
            key=lambda x: x[1],
            reverse=True,
        )
        if top_k:
            results = results[:top_k]
        return results


class LLMReranker(BaseReranker):
    """LLM-based reranker that asks a model to score relevance 0-10."""

    def __init__(self, llm: Optional[Any] = None, model_name: Optional[str] = None):
        self._llm = llm
        self.model_name = model_name or settings.LLM_RERANKER_MODEL or settings.LLM_MODEL

    def _get_llm(self) -> Any:
        if self._llm is None:
            from langchain_openai import ChatOpenAI
            self._llm = ChatOpenAI(
                openai_api_base=settings.LLM_BASE_URL,
                openai_api_key=settings.LLM_API_KEY,
                model=self.model_name,
                temperature=0.0,
                max_tokens=16,
            )
        return self._llm

    def _parse_score(self, text: str) -> float:
        import re
        match = re.search(r"\b(\d+(?:\.\d+)?)\b", text)
        if match:
            score = float(match.group(1))
            return max(0.0, min(10.0, score)) / 10.0
        return 0.0

    def rerank(
        self,
        query: str,
        documents: List[LCDocument],
        top_k: Optional[int] = None,
    ) -> List[Tuple[LCDocument, float]]:
        if not documents:
            return []

        llm = self._get_llm()
        prompt = (
            "You are a relevance judge. For each document below, rate how relevant "
            f"it is to the query on a scale of 0 to 10.\n\nQuery: {query}\n\nDocuments:\n"
        )
        for i, doc in enumerate(documents, 1):
            prompt += f"{i}. {doc.page_content[:500]}\n"
        prompt += (
            "\nReturn only a JSON object mapping the document number to its score, "
            'e.g. {"1": 9, "2": 3}. No explanation.'
        )

        try:
            response = llm.invoke(prompt)
            text = response.content if hasattr(response, "content") else str(response)
            import json
            try:
                scores_map = json.loads(text)
            except json.JSONDecodeError:
                scores_map = {}
        except Exception as e:
            logger.info(f"[LLMReranker] invocation failed: {e}")
            scores_map = {}

        results: List[Tuple[LCDocument, float]] = []
        for i, doc in enumerate(documents, 1):
            key = str(i)
            score = scores_map.get(key)
            if score is None:
                score = self._parse_score(text) if i == 1 else 0.0
            results.append((doc, float(score)))

        results = sorted(results, key=lambda x: x[1], reverse=True)
        if top_k:
            results = results[:top_k]
        return results


def get_reranker(reranker_type: Optional[str] = None, llm: Optional[Any] = None) -> BaseReranker:
    rtype = (reranker_type or settings.RERANKER_TYPE).lower()
    if rtype in ("cross_encoder", "cross-encoder", "crossencoder"):
        return CrossEncoderReranker()
    if rtype in ("llm", "openai"):
        return LLMReranker(llm=llm)
    return NoOpReranker()
