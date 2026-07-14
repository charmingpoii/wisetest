"""RAG evaluation framework."""
from app.evaluation.dataset import load_dataset, save_dataset
from app.evaluation.metrics import compute_metrics, mrr, ndcg_at_k, precision_at_k, recall_at_k
from app.evaluation.runner import EvalRunner
from app.evaluation.schemas import EvalDataset, EvalMetrics, EvalQuery, EvalResult

__all__ = [
    "load_dataset",
    "save_dataset",
    "compute_metrics",
    "mrr",
    "ndcg_at_k",
    "precision_at_k",
    "recall_at_k",
    "EvalRunner",
    "EvalDataset",
    "EvalMetrics",
    "EvalQuery",
    "EvalResult",
]
