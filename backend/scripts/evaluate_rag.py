#!/usr/bin/env python3
"""CLI entrypoint for offline RAG evaluation.

Example:
    python scripts/evaluate_rag.py \\
        --dataset data/eval_datasets/sample.json \\
        --strategies dense dense_rerank hybrid \\
        --k 1 3 5 10 \\
        --output results/eval_report.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

# Allow running from repo root or backend directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.evaluation.dataset import load_dataset
from app.evaluation.exporters import export_csv, export_json, export_markdown
from app.evaluation.runner import EvalRunner
from app.services.rag_service import rag_service


def main():
    parser = argparse.ArgumentParser(description="Run RAG retrieval evaluation")
    parser.add_argument("--dataset", required=True, help="Path to JSON evaluation dataset")
    parser.add_argument(
        "--strategies",
        nargs="+",
        default=["dense", "dense_rerank", "hybrid"],
        help="Retrieval strategies to evaluate",
    )
    parser.add_argument("--k", nargs="+", type=int, default=[1, 3, 5, 10], help="K values for metrics")
    parser.add_argument("--output", default="results/eval_report.json", help="Output JSON path")
    parser.add_argument("--csv", help="Optional CSV output path")
    parser.add_argument("--markdown", help="Optional Markdown output path")
    parser.add_argument("--include-raw", action="store_true", help="Include per-query rankings")
    args = parser.parse_args()

    if not os.path.exists(args.dataset):
        print(f"Dataset not found: {args.dataset}", file=sys.stderr)
        sys.exit(1)

    dataset = load_dataset(args.dataset)
    print(f"Loaded dataset: {dataset.name} ({len(dataset.queries)} queries)")

    runner = EvalRunner(
        vectorstore=rag_service.vectorstore,
        embeddings=rag_service.embeddings,
        config=settings,
    )
    result = runner.run(
        dataset=dataset,
        strategies=args.strategies,
        k_values=args.k,
        include_raw=args.include_raw,
    )

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    export_json(result, args.output)
    print(f"JSON report written to: {args.output}")

    if args.csv:
        os.makedirs(os.path.dirname(args.csv) or ".", exist_ok=True)
        export_csv(result, args.csv)
        print(f"CSV report written to: {args.csv}")

    if args.markdown:
        os.makedirs(os.path.dirname(args.markdown) or ".", exist_ok=True)
        with open(args.markdown, "w", encoding="utf-8") as f:
            f.write(export_markdown(result))
        print(f"Markdown report written to: {args.markdown}")

    print("\n" + export_markdown(result))


if __name__ == "__main__":
    main()
