#!/usr/bin/env python3
"""Convenience script to run baseline RAG evaluations across standard strategies.

Example:
    cd backend
    python scripts/run_baseline_eval.py --dataset data/eval_datasets/sample-login-system.json
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.evaluation.dataset import load_dataset
from app.evaluation.experiment import generate_experiment_id, version_from_settings
from app.evaluation.exporters import export_json, export_markdown
from app.evaluation.runner import EvalRunner
from app.services.rag_service import rag_service


def main():
    parser = argparse.ArgumentParser(description="Run baseline RAG evaluation")
    parser.add_argument("--dataset", required=True, help="Path to JSON evaluation dataset")
    parser.add_argument(
        "--strategies",
        nargs="+",
        default=["dense", "dense_rerank", "hybrid"],
        help="Retrieval strategies to evaluate",
    )
    parser.add_argument("--k", nargs="+", type=int, default=[1, 3, 5, 10], help="K values")
    parser.add_argument("--output-dir", default="results", help="Directory for output reports")
    parser.add_argument("--experiment-id", help="Optional experiment ID (auto-generated if omitted)")
    parser.add_argument("--include-raw", action="store_true", help="Include per-query rankings")
    args = parser.parse_args()

    if not os.path.exists(args.dataset):
        print(f"Dataset not found: {args.dataset}", file=sys.stderr)
        sys.exit(1)

    dataset = load_dataset(args.dataset)
    print(f"Loaded dataset: {dataset.name} ({len(dataset.queries)} queries)")

    experiment_id = args.experiment_id or generate_experiment_id()
    version = version_from_settings(settings)
    print(f"Experiment ID: {experiment_id}")
    print(f"Generation version: {version}")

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

    os.makedirs(args.output_dir, exist_ok=True)
    base_name = f"{dataset.name}_{experiment_id}"
    json_path = os.path.join(args.output_dir, f"{base_name}.json")
    md_path = os.path.join(args.output_dir, f"{base_name}.md")

    export_json(result, json_path)
    print(f"JSON report written to: {json_path}")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(export_markdown(result))
    print(f"Markdown report written to: {md_path}")

    print("\n" + export_markdown(result))


if __name__ == "__main__":
    main()
