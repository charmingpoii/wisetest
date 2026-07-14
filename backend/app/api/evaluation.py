"""RAG evaluation API endpoints."""
import os
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import check_permission, get_current_user
from app.db.models import RAGEvalDataset, RAGEvalRun, User
from app.db.session import get_db
from app.evaluation.dataset import ensure_dataset_dir, load_dataset, save_dataset
from app.evaluation.exporters import export_markdown
from app.evaluation.runner import EvalRunner
from app.evaluation.schemas import EvalDataset, EvalResult
from app.schemas.evaluation import (
    RAGEvalDatasetCreate,
    RAGEvalDatasetList,
    RAGEvalDatasetOut,
    RAGEvalMetricsOut,
    RAGEvalRunList,
    RAGEvalRunOut,
    RAGEvalRunRequest,
)
from app.services.rag_service import rag_service

router = APIRouter(prefix="/evaluation", tags=["RAG 评估"])


def _dataset_out(db_dataset: RAGEvalDataset) -> RAGEvalDatasetOut:
    return RAGEvalDatasetOut(
        id=db_dataset.id,
        name=db_dataset.name,
        description=db_dataset.description,
        document_ids=db_dataset.document_ids or [],
        query_count=len(db_dataset.queries or []),
        version=db_dataset.version or "1.0",
        created_at=db_dataset.created_at.isoformat() if db_dataset.created_at else None,
    )


def _run_out(db_run: RAGEvalRun) -> RAGEvalRunOut:
    metrics = [
        RAGEvalMetricsOut(
            strategy=m["strategy"],
            recall_at_k={str(k): v for k, v in m.get("recall_at_k", {}).items()},
            precision_at_k={str(k): v for k, v in m.get("precision_at_k", {}).items()},
            ndcg_at_k={str(k): v for k, v in m.get("ndcg_at_k", {}).items()},
            mrr=m.get("mrr", 0.0),
            mean_latency_ms=m.get("mean_latency_ms", 0.0),
            query_count=m.get("query_count", 0),
        )
        for m in (db_run.metrics or [])
    ]
    return RAGEvalRunOut(
        id=db_run.id,
        dataset_id=db_run.dataset_id,
        name=db_run.name,
        strategies=db_run.strategies or [],
        k_values=db_run.k_values or [],
        metrics=metrics,
        status=db_run.status or "completed",
        error_message=db_run.error_message,
        created_at=db_run.created_at.isoformat() if db_run.created_at else None,
    )


@router.get("/datasets")
def list_datasets(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    total = db.query(RAGEvalDataset).count()
    items = (
        db.query(RAGEvalDataset)
        .order_by(RAGEvalDataset.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {"code": 200, "data": RAGEvalDatasetList(total=total, items=[_dataset_out(i) for i in items]).model_dump()}


@router.post("/datasets")
def create_dataset(
    body: RAGEvalDatasetCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("knowledge:eval")),
):
    try:
        dataset = EvalDataset.model_validate(body.model_dump())
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"数据集格式错误: {e}")

    dataset_dir = ensure_dataset_dir()
    file_path = os.path.join(dataset_dir, f"eval_dataset_{body.name}_{int(time.time())}.json")
    save_dataset(dataset, file_path)

    db_dataset = RAGEvalDataset(
        name=body.name,
        description=body.description,
        document_ids=body.document_ids,
        queries=[q.model_dump() for q in dataset.queries],
        file_path=file_path,
        version=body.version,
        created_by=current_user.id,
    )
    db.add(db_dataset)
    db.commit()
    db.refresh(db_dataset)
    return {"code": 200, "data": _dataset_out(db_dataset).model_dump()}


@router.get("/datasets/{dataset_id}")
def get_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    db_dataset = db.query(RAGEvalDataset).filter(RAGEvalDataset.id == dataset_id).first()
    if not db_dataset:
        raise HTTPException(status_code=404, detail="数据集不存在")
    return {"code": 200, "data": _dataset_out(db_dataset).model_dump()}


@router.get("/datasets/{dataset_id}/queries")
def get_dataset_queries(
    dataset_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    db_dataset = db.query(RAGEvalDataset).filter(RAGEvalDataset.id == dataset_id).first()
    if not db_dataset:
        raise HTTPException(status_code=404, detail="数据集不存在")
    return {"code": 200, "data": db_dataset.queries or []}


@router.post("/datasets/{dataset_id}/run")
def run_evaluation(
    dataset_id: int,
    body: RAGEvalRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("knowledge:eval")),
):
    db_dataset = db.query(RAGEvalDataset).filter(RAGEvalDataset.id == dataset_id).first()
    if not db_dataset:
        raise HTTPException(status_code=404, detail="数据集不存在")

    if not db_dataset.file_path or not os.path.exists(db_dataset.file_path):
        raise HTTPException(status_code=400, detail="数据集文件不存在，请重新导入")

    dataset = EvalDataset(
        name=db_dataset.name,
        version=db_dataset.version,
        description=db_dataset.description,
        document_ids=db_dataset.document_ids or [],
        queries=[],
    )
    # Build dataset from stored queries
    from app.evaluation.schemas import EvalQuery, EvalChunkReference
    queries = []
    for q in db_dataset.queries or []:
        refs = [EvalChunkReference.model_validate(r) for r in q.get("relevant_chunks", [])]
        queries.append(EvalQuery(query=q["query"], relevant_chunks=refs, metadata=q.get("metadata")))
    dataset.queries = queries

    run_name = f"{dataset.name} - {', '.join(body.strategies)}"
    db_run = RAGEvalRun(
        dataset_id=dataset_id,
        name=run_name,
        strategies=body.strategies,
        k_values=body.k_values,
        status="running",
        created_by=current_user.id,
    )
    db.add(db_run)
    db.commit()
    db.refresh(db_run)

    try:
        runner = EvalRunner(
            vectorstore=rag_service.vectorstore,
            embeddings=rag_service.embeddings,
            config=settings,
        )
        result: EvalResult = runner.run(
            dataset=dataset,
            strategies=body.strategies,
            k_values=body.k_values,
            include_raw=body.include_raw,
        )
        db_run.metrics = [m.model_dump() for m in result.metrics]
        db_run.raw_results = result.per_query_results
        db_run.status = "completed"
    except Exception as e:
        db_run.status = "failed"
        db_run.error_message = str(e)
        db.commit()
        db.refresh(db_run)
        raise HTTPException(status_code=500, detail=f"评估运行失败: {e}")

    db.commit()
    db.refresh(db_run)
    return {"code": 200, "data": _run_out(db_run).model_dump()}


@router.get("/runs")
def list_runs(
    dataset_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    query = db.query(RAGEvalRun)
    if dataset_id:
        query = query.filter(RAGEvalRun.dataset_id == dataset_id)
    total = query.count()
    items = query.order_by(RAGEvalRun.created_at.desc()).offset(skip).limit(limit).all()
    return {"code": 200, "data": RAGEvalRunList(total=total, items=[_run_out(i) for i in items]).model_dump()}


@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    db_run = db.query(RAGEvalRun).filter(RAGEvalRun.id == run_id).first()
    if not db_run:
        raise HTTPException(status_code=404, detail="评估记录不存在")
    return {"code": 200, "data": _run_out(db_run).model_dump()}


@router.get("/runs/{run_id}/markdown")
def get_run_markdown(
    run_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("knowledge:eval")),
):
    db_run = db.query(RAGEvalRun).filter(RAGEvalRun.id == run_id).first()
    if not db_run:
        raise HTTPException(status_code=404, detail="评估记录不存在")

    db_dataset = db.query(RAGEvalDataset).filter(RAGEvalDataset.id == db_run.dataset_id).first()
    from app.evaluation.schemas import EvalQuery, EvalChunkReference
    queries = []
    for q in db_dataset.queries or []:
        refs = [EvalChunkReference.model_validate(r) for r in q.get("relevant_chunks", [])]
        queries.append(EvalQuery(query=q["query"], relevant_chunks=refs, metadata=q.get("metadata")))

    dataset = EvalDataset(
        name=db_dataset.name,
        version=db_dataset.version,
        description=db_dataset.description,
        document_ids=db_dataset.document_ids or [],
        queries=queries,
    )
    metrics = [EvalMetricsOut.model_validate(m) for m in db_run.metrics or []]
    # Convert metrics to EvalMetrics
    from app.evaluation.schemas import EvalMetrics
    eval_metrics = [
        EvalMetrics(
            strategy=m.strategy,
            recall_at_k={int(k): v for k, v in m.recall_at_k.items()},
            precision_at_k={int(k): v for k, v in m.precision_at_k.items()},
            ndcg_at_k={int(k): v for k, v in m.ndcg_at_k.items()},
            mrr=m.mrr,
            mean_latency_ms=m.mean_latency_ms,
            query_count=m.query_count,
        )
        for m in metrics
    ]
    result = EvalResult(dataset=dataset, metrics=eval_metrics)
    return {"code": 200, "data": export_markdown(result)}
