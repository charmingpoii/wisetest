"""Evaluation runner: execute retrieval strategies and compute metrics."""
import time
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import Document as LCDocument

from app.core.config import settings
from app.evaluation.dataset import load_dataset
from app.evaluation.metrics import compute_metrics, mrr
from app.evaluation.schemas import EvalDataset, EvalMetrics, EvalQuery, EvalResult
from app.services.retrieval import build as build_strategy
from app.services.retrieval.base import RetrievalStrategy


def _doc_key(doc: LCDocument) -> str:
    """Stable key for a retrieved document."""
    return doc.metadata.get("chunk_id") or doc.page_content


def _is_relevant(doc: LCDocument, refs: List[Dict[str, Any]]) -> bool:
    """Check whether a retrieved document matches any relevant chunk reference."""
    chunk_id = doc.metadata.get("chunk_id")
    content = doc.page_content
    for ref in refs:
        if ref.get("chunk_id") and ref["chunk_id"] == chunk_id:
            return True
        substring = ref.get("content_substring")
        if substring and substring in content:
            return True
    return False


class EvalRunner:
    """Run RAG evaluation for a dataset against multiple retrieval strategies."""

    def __init__(
        self,
        vectorstore,
        embeddings=None,
        config: Optional[Any] = None,
    ):
        self.vectorstore = vectorstore
        self.embeddings = embeddings
        self.config = config or settings

    def _build_strategy(self, name: str) -> RetrievalStrategy:
        return build_strategy(name, self.vectorstore, self.embeddings, self.config)

    def _run_strategy_for_query(
        self,
        strategy: RetrievalStrategy,
        query: EvalQuery,
        document_ids: List[int],
        top_k: int,
    ) -> Tuple[List[LCDocument], float]:
        filter_metadata = {"document_id": {"$in": document_ids}} if document_ids else None
        start = time.perf_counter()
        results = strategy.search(query.query, top_k=top_k, filter_metadata=filter_metadata)
        latency_ms = (time.perf_counter() - start) * 1000
        return [doc for doc, _ in results], latency_ms

    def run(
        self,
        dataset: EvalDataset,
        strategies: List[str],
        k_values: List[int],
        include_raw: bool = False,
    ) -> EvalResult:
        """Run evaluation and return metrics."""
        max_k = max(k_values)
        relevant_sets: List[set] = []
        per_query_results: List[Dict[str, Any]] = []

        for query in dataset.queries:
            relevant = {ref.chunk_id for ref in query.relevant_chunks if ref.chunk_id}
            for ref in query.relevant_chunks:
                if ref.content_substring:
                    relevant.add(ref.content_substring)
            relevant_sets.append(relevant)

        metrics: List[EvalMetrics] = []
        for strategy_name in strategies:
            strategy = self._build_strategy(strategy_name)
            retrieved_lists: List[List[str]] = []
            latencies: List[float] = []
            strategy_raw: List[Dict[str, Any]] = []

            for query, relevant in zip(dataset.queries, relevant_sets):
                docs, latency = self._run_strategy_for_query(
                    strategy, query, dataset.document_ids, top_k=max_k
                )
                retrieved = [_doc_key(doc) for doc in docs]
                retrieved_lists.append(retrieved)
                latencies.append(latency)

                if include_raw:
                    strategy_raw.append({
                        "query": query.query,
                        "retrieved": retrieved,
                        "relevant": list(relevant),
                        "latency_ms": latency,
                    })

            computed = compute_metrics(relevant_sets, retrieved_lists, k_values)
            mrr_value = sum(
                mrr(relevant, retrieved) for relevant, retrieved in zip(relevant_sets, retrieved_lists)
            ) / len(relevant_sets) if relevant_sets else 0.0

            metrics.append(EvalMetrics(
                strategy=strategy_name,
                recall_at_k={k: v["recall"] for k, v in computed.items()},
                precision_at_k={k: v["precision"] for k, v in computed.items()},
                ndcg_at_k={k: v["ndcg"] for k, v in computed.items()},
                mrr=mrr_value,
                mean_latency_ms=sum(latencies) / len(latencies) if latencies else 0.0,
                query_count=len(dataset.queries),
            ))

            if include_raw:
                per_query_results.append({
                    "strategy": strategy_name,
                    "queries": strategy_raw,
                })

        return EvalResult(
            dataset=dataset,
            metrics=metrics,
            per_query_results=per_query_results if include_raw else None,
        )

    def run_from_file(
        self,
        path: str,
        strategies: List[str],
        k_values: List[int],
        include_raw: bool = False,
    ) -> EvalResult:
        dataset = load_dataset(path)
        return self.run(dataset, strategies, k_values, include_raw)
