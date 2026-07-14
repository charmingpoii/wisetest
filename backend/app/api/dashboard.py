from datetime import datetime, timedelta
from typing import Any, Dict, List
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.db.models import User, Document, ChatHistory, TestCaseOutline, TestCaseRuleTemplate, Category, TestCase

router = APIRouter(prefix="/dashboard", tags=["系统看板"])


PUBLIC_VIS = ["public", "system"]


def _get_recent_7_days(db: Session, fields: List[str]) -> List[Dict[str, Any]]:
    """Build last-7-day trend for requested fields.

    Supported fields: chats, docs, testcases, adopted.
    """
    today = datetime.utcnow().date()
    dates = [today - timedelta(days=i) for i in range(6, -1, -1)]
    result = []
    for d in dates:
        start = datetime(d.year, d.month, d.day)
        end = start + timedelta(days=1)
        row: Dict[str, Any] = {"date": d.isoformat()}
        if "chats" in fields:
            row["chats"] = (
                db.query(ChatHistory)
                .filter(ChatHistory.created_at >= start)
                .filter(ChatHistory.created_at < end)
                .count()
            )
        if "docs" in fields:
            row["docs"] = (
                db.query(Document)
                .filter(Document.created_at >= start)
                .filter(Document.created_at < end)
                .count()
            )
        if "testcases" in fields:
            row["testcases"] = (
                db.query(TestCaseOutline)
                .filter(TestCaseOutline.created_at >= start)
                .filter(TestCaseOutline.created_at < end)
                .count()
            )
        if "adopted" in fields:
            row["adopted"] = (
                db.query(TestCase)
                .filter(TestCase.created_at >= start)
                .filter(TestCase.created_at < end)
                .filter(TestCase.approval_status == "approved")
                .count()
            )
        result.append(row)
    return result


def _get_rag_stats(db: Session, current_user: User) -> Dict[str, Any]:
    """RAG / knowledge-base stats."""
    docs_total = db.query(Document).count()
    docs_completed = db.query(Document).filter(Document.status == "completed").count()
    users_total = db.query(User).count()
    chats_total = db.query(ChatHistory).filter(ChatHistory.user_id == current_user.id).count()

    doc_category_counts = (
        db.query(Category.name, func.count(Document.id))
        .join(Document, Document.category_id == Category.id)
        .filter(Document.status == "completed")
        .group_by(Category.name)
        .all()
    )
    uncategorized = (
        db.query(func.count(Document.id))
        .filter(Document.status == "completed")
        .filter(Document.category_id.is_(None))
        .scalar()
    )
    doc_distribution = [
        {"name": name, "count": count}
        for name, count in doc_category_counts
    ] + ([{"name": "未分类", "count": uncategorized}] if uncategorized else [])
    doc_distribution.sort(key=lambda x: x["count"], reverse=True)

    recent_docs = (
        db.query(Document)
        .order_by(Document.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "users": {"total": users_total},
        "documents": {"total": docs_total, "completed": docs_completed},
        "chats": {"total": chats_total},
        "doc_distribution": doc_distribution,
        "recent_docs": [
            {
                "id": d.id,
                "original_name": d.original_name,
                "status": d.status,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in recent_docs
        ],
    }


def _get_testcase_stats(db: Session) -> Dict[str, Any]:
    """Test-case / 慧测中心 stats."""
    outlines_total = db.query(TestCaseOutline).count()
    outlines_completed = db.query(TestCaseOutline).filter(TestCaseOutline.status == "completed").count()

    rules_total = (
        db.query(TestCaseRuleTemplate)
        .filter(TestCaseRuleTemplate.is_active == True)
        .filter(TestCaseRuleTemplate.visibility.in_(PUBLIC_VIS))
        .count()
    )
    recent_rules = (
        db.query(TestCaseRuleTemplate)
        .filter(TestCaseRuleTemplate.is_active == True)
        .filter(TestCaseRuleTemplate.visibility.in_(PUBLIC_VIS))
        .order_by(TestCaseRuleTemplate.created_at.desc())
        .limit(5)
        .all()
    )

    tc_total = db.query(TestCase).count()
    tc_approved = db.query(TestCase).filter(TestCase.approval_status == "approved").count()
    tc_rejected = db.query(TestCase).filter(TestCase.approval_status == "rejected").count()
    adoption_rate = round(tc_approved / (tc_approved + tc_rejected), 4) if (tc_approved + tc_rejected) else 0

    downloaded_outlines = (
        db.query(TestCaseOutline)
        .filter(TestCaseOutline.status == "completed")
        .filter(TestCaseOutline.download_count > 0)
        .count()
    ) if outlines_completed else 0
    download_rate = round(downloaded_outlines / outlines_completed, 4) if outlines_completed else 0

    total_scenes_completed = (
        db.query(func.coalesce(func.sum(TestCaseOutline.total_scenes), 0))
        .filter(TestCaseOutline.status == "completed")
        .scalar()
    ) or 0
    covered_scenes = (
        db.query(func.count())
        .select_from(
            db.query(TestCase.outline_id, TestCase.scene_index)
            .filter(TestCase.scene_index.isnot(None))
            .distinct()
            .subquery()
        )
        .scalar()
    ) or 0
    scene_coverage_rate = round(covered_scenes / total_scenes_completed, 4) if total_scenes_completed else 0

    quality = {
        "adoption_rate": adoption_rate,
        "total_cases": tc_total,
        "scene_coverage_rate": scene_coverage_rate,
        "testcase_download_rate": download_rate,
    }

    scene_coverage = {
        "covered": covered_scenes,
        "uncovered": max(0, total_scenes_completed - covered_scenes),
    }

    trend = _get_recent_7_days(db, fields=["testcases", "adopted"])

    return {
        "outlines": {"total": outlines_total, "completed": outlines_completed},
        "quality": quality,
        "scene_coverage": scene_coverage,
        "rules": {"public_total": rules_total},
        "recent_rules": [
            {
                "id": r.id,
                "name": r.name,
                "visibility": r.visibility,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recent_rules
        ],
        "trend": trend,
    }


@router.get("/stats")
def dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """聚合看板统计数据（兼容旧版，返回全部指标）。"""
    rag_data = _get_rag_stats(db, current_user)
    testcase_data = _get_testcase_stats(db)
    return {
        "code": 200,
        "data": {**rag_data, **testcase_data},
    }


@router.get("/stats/rag")
def dashboard_stats_rag(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """RAG / 知识库看板数据。"""
    return {
        "code": 200,
        "data": _get_rag_stats(db, current_user),
    }


@router.get("/stats/testcase")
def dashboard_stats_testcase(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """慧测中心 / 测试用例看板数据。"""
    return {
        "code": 200,
        "data": _get_testcase_stats(db),
    }
