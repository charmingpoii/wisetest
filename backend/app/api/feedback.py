from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import check_permission, get_user_permissions
from app.db.models import ContentEvaluation, User
from app.db.session import get_db
from app.schemas.feedback import (
    EvaluationCreate,
    EvaluationOut,
    EvaluationSummary,
    EvaluationUpdate,
    NegativeStatusUpdate,
)
from app.services.feedback_service import (
    InvalidEvaluationTarget,
    create_evaluation,
    evaluation_dict,
    summarize_evaluations,
)


router = APIRouter(prefix="/feedback/evaluations", tags=["Content feedback"])


def _enabled() -> None:
    if not settings.FEATURE_CONTENT_FEEDBACK:
        raise HTTPException(status_code=404, detail="Content feedback is disabled")


@router.post("")
def create_content_evaluation(
    body: EvaluationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:feedback:create")),
):
    _enabled()
    try:
        evaluation = create_evaluation(db, current_user.id, body)
    except InvalidEvaluationTarget as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"code": 200, "data": EvaluationOut(**evaluation_dict(evaluation, include_snapshot=True)).model_dump()}


@router.get("")
def list_content_evaluations(
    target_type: Optional[str] = None,
    target_key: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view", "wiki:feedback:create")),
):
    _enabled()
    query = db.query(ContentEvaluation).filter(ContentEvaluation.is_active.is_(True))
    if target_type:
        query = query.filter(ContentEvaluation.target_type == target_type)
    if target_key:
        query = query.filter(ContentEvaluation.target_key == target_key)
    total = query.count()
    items = query.order_by(ContentEvaluation.updated_at.desc()).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [EvaluationOut(**evaluation_dict(item)).model_dump() for item in items],
        },
    }


@router.get("/summary")
def get_content_evaluation_summary(
    target_type: str,
    target_key: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("document:view", "wiki:feedback:create")),
):
    _enabled()
    items = db.query(ContentEvaluation).filter(
        ContentEvaluation.target_type == target_type,
        ContentEvaluation.target_key == target_key,
        ContentEvaluation.is_active.is_(True),
    ).all()
    return {"code": 200, "data": EvaluationSummary(**summarize_evaluations(items)).model_dump()}


@router.get("/negative")
def list_negative_evaluations(
    status: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("wiki:feedback:manage")),
):
    _enabled()
    query = db.query(ContentEvaluation).filter(
        ContentEvaluation.is_active.is_(True),
        or_(ContentEvaluation.vote == -1, ContentEvaluation.rating <= 2),
    )
    if status:
        query = query.filter(ContentEvaluation.negative_status == status)
    total = query.count()
    items = query.order_by(ContentEvaluation.updated_at.desc()).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [EvaluationOut(**evaluation_dict(item, include_snapshot=True)).model_dump() for item in items],
        },
    }


@router.patch("/{evaluation_id}")
def update_content_evaluation(
    evaluation_id: int,
    body: EvaluationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:feedback:create", "wiki:feedback:manage")),
):
    _enabled()
    evaluation = db.query(ContentEvaluation).filter(
        ContentEvaluation.id == evaluation_id,
        ContentEvaluation.is_active.is_(True),
    ).first()
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    permissions = {item.code for item in get_user_permissions(db, current_user.id)}
    is_manager = current_user.is_superuser or "wiki:feedback:manage" in permissions
    if evaluation.user_id != current_user.id and not is_manager:
        raise HTTPException(status_code=403, detail="Cannot update another user's evaluation")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(evaluation, key, value)
    if evaluation.vote == -1 or (evaluation.rating is not None and evaluation.rating <= 2):
        evaluation.negative_status = "open"
    db.commit()
    db.refresh(evaluation)
    return {"code": 200, "data": EvaluationOut(**evaluation_dict(evaluation, include_snapshot=evaluation.user_id == current_user.id)).model_dump()}


@router.delete("/{evaluation_id}")
def revoke_content_evaluation(
    evaluation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:feedback:create", "wiki:feedback:manage")),
):
    _enabled()
    evaluation = db.query(ContentEvaluation).filter(ContentEvaluation.id == evaluation_id).first()
    if not evaluation or not evaluation.is_active:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    permissions = {item.code for item in get_user_permissions(db, current_user.id)}
    is_manager = current_user.is_superuser or "wiki:feedback:manage" in permissions
    if evaluation.user_id != current_user.id and not is_manager:
        raise HTTPException(status_code=403, detail="Cannot revoke another user's evaluation")
    evaluation.is_active = False
    db.commit()
    return {"code": 200, "message": "Evaluation revoked"}


@router.patch("/{evaluation_id}/negative-status")
def update_negative_status(
    evaluation_id: int,
    body: NegativeStatusUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("wiki:feedback:manage")),
):
    _enabled()
    evaluation = db.query(ContentEvaluation).filter(ContentEvaluation.id == evaluation_id).first()
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    evaluation.negative_status = body.status
    db.commit()
    db.refresh(evaluation)
    return {"code": 200, "data": EvaluationOut(**evaluation_dict(evaluation, include_snapshot=True)).model_dump()}
