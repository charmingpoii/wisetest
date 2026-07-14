"""Export evaluation results to JSON / CSV / Markdown."""
import csv
import json
from typing import Any, Dict, List

from app.evaluation.schemas import EvalMetrics, EvalResult


def export_json(result: EvalResult, path: str) -> str:
    """Export result to JSON file."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(), f, ensure_ascii=False, indent=2)
    return path


def export_csv(result: EvalResult, path: str) -> str:
    """Export per-strategy metrics to CSV."""
    rows: List[Dict[str, Any]] = []
    for metric in result.metrics:
        row = {"strategy": metric.strategy, "mrr": metric.mrr, "mean_latency_ms": metric.mean_latency_ms}
        for k, v in metric.recall_at_k.items():
            row[f"recall@{k}"] = v
        for k, v in metric.precision_at_k.items():
            row[f"precision@{k}"] = v
        for k, v in metric.ndcg_at_k.items():
            row[f"ndcg@{k}"] = v
        rows.append(row)

    if not rows:
        return path

    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return path


def export_markdown(result: EvalResult) -> str:
    """Export result to Markdown table."""
    lines = [
        f"# RAG Evaluation Report: {result.dataset.name}",
        "",
        f"- Version: {result.dataset.version}",
        f"- Queries: {len(result.dataset.queries)}",
        f"- Strategies: {', '.join(m.strategy for m in result.metrics)}",
        "",
        "| Strategy | MRR | Mean Latency (ms) | Recall@K | Precision@K | NDCG@K |",
        "|----------|-----|-------------------|----------|-------------|--------|",
    ]

    def _fmt_k(d: Dict[int, float]) -> str:
        return ", ".join(f"@{k}: {v:.3f}" for k, v in sorted(d.items()))

    for metric in result.metrics:
        lines.append(
            f"| {metric.strategy} | {metric.mrr:.3f} | {metric.mean_latency_ms:.1f} | "
            f"{_fmt_k(metric.recall_at_k)} | {_fmt_k(metric.precision_at_k)} | {_fmt_k(metric.ndcg_at_k)} |"
        )

    return "\n".join(lines)
