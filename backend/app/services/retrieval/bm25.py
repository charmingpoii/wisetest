"""BM25 keyword retrieval over Chroma chunks."""
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument
from langchain_community.vectorstores import Chroma

from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.services.retrieval.base import RetrievalStrategy


def _char_bigram_tokenize(text: str) -> List[str]:
    """Tokenize text into overlapping character bigrams. Chinese-friendly."""
    text = text.strip().lower()
    if len(text) <= 2:
        return [text] if text else []
    return [text[i : i + 2] for i in range(len(text) - 1)]


def _jieba_tokenize(text: str) -> List[str]:
    try:
        import jieba
        return [t.strip().lower() for t in jieba.lcut(text) if t.strip()]
    except Exception as e:
        logger.info(f"[BM25] jieba tokenizer failed: {e}, fallback to char_bigram")
        return _char_bigram_tokenize(text)


def tokenize(text: str, tokenizer: str = "char_bigram") -> List[str]:
    if tokenizer == "jieba":
        return _jieba_tokenize(text)
    return _char_bigram_tokenize(text)


class BM25Retrieval(RetrievalStrategy):
    """BM25 keyword retrieval built from Chroma chunks matching a metadata filter.

    This strategy is typically used as a component inside HybridRetrieval rather
    than as a standalone strategy.
    """

    name = "bm25"

    def __init__(self, vectorstore: Chroma, tokenizer: Optional[str] = None):
        self.vectorstore = vectorstore
        self.tokenizer = tokenizer or settings.BM25_TOKENIZER

    def _fetch_chunks(
        self,
        filter_metadata: Optional[Dict[str, Any]] = None,
        limit: int = 1000,
    ) -> List[LCDocument]:
        """Fetch chunk documents from Chroma with optional metadata filter."""
        kwargs: Dict[str, Any] = {"include": ["documents", "metadatas"]}
        if filter_metadata:
            kwargs["where"] = filter_metadata
        try:
            data = self.vectorstore._collection.get(**kwargs)
        except Exception as e:
            logger.info(f"[BM25] failed to fetch chunks: {e}")
            return []

        ids = data.get("ids") or []
        documents = data.get("documents") or []
        metadatas = data.get("metadatas") or []

        docs: List[LCDocument] = []
        for idx, doc_id in enumerate(ids):
            content = documents[idx] if idx < len(documents) else ""
            meta = metadatas[idx] if idx < len(metadatas) else {}
            meta = meta or {}
            meta["chunk_id"] = doc_id
            docs.append(LCDocument(page_content=content or "", metadata=meta))

        return docs

    def search(
        self,
        query: str,
        top_k: int,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[Tuple[LCDocument, float]]:
        docs = self._fetch_chunks(filter_metadata)
        if not docs:
            return []

        tokenized_corpus = [tokenize(d.page_content, self.tokenizer) for d in docs]
        if not any(tokenized_corpus):
            return []

        try:
            from rank_bm25 import BM25Okapi
        except ImportError as e:
            logger.info(f"[BM25] rank_bm25 not installed: {e}")
            return []

        bm25 = BM25Okapi(tokenized_corpus)
        query_tokens = tokenize(query, self.tokenizer)
        scores = bm25.get_scores(query_tokens)

        ranked = sorted(zip(docs, scores), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]
