from datetime import UTC, datetime, timedelta
from typing import Any, Dict, List
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.core.time import utc_now
from app.db.models import (
    User,
    Document,
    ChatHistory,
    TestCaseOutline,
    TestCaseRuleTemplate,
    TestCaseSkill,
    Category,
    TestCase,
    WikiPage,
)

router = APIRouter(prefix="/dashboard", tags=["系统看板"])


PUBLIC_VIS = ["public", "system"]


def _get_recent_7_days(db: Session, fields: List[str]) -> List[Dict[str, Any]]:
    """Build last-7-day trend for requested fields.

    Supported fields: chats, docs, testcases, adopted.
    """
    today = utc_now().date()
    dates = [today - timedelta(days=i) for i in range(6, -1, -1)]
    start = datetime(dates[0].year, dates[0].month, dates[0].day, tzinfo=UTC)
    field_models = {
        "chats": (ChatHistory, []),
        "docs": (Document, []),
        "testcases": (TestCase, []),
        "adopted": (TestCase, [TestCase.approval_status == "approved"]),
    }
    counts: Dict[str, Dict[str, int]] = {}
    for field in fields:
        model, filters = field_models[field]
        rows = (
            db.query(func.date(model.created_at), func.count(model.id))
            .filter(model.created_at >= start, *filters)
            .group_by(func.date(model.created_at))
            .all()
        )
        counts[field] = {str(day): int(count) for day, count in rows}
    return [
        {"date": day.isoformat(), **{field: counts[field].get(day.isoformat(), 0) for field in fields}}
        for day in dates
    ]


def _get_rag_stats(db: Session, current_user: User) -> Dict[str, Any]:
    """RAG / knowledge-base stats."""
    docs_total, docs_completed = db.query(
        func.count(Document.id),
        func.count(Document.id).filter(Document.status == "completed"),
    ).one()
    users_total = db.query(User).count()
    chats_total = db.query(ChatHistory).filter(ChatHistory.user_id == current_user.id).count()
    categories_total = db.query(Category).count()
    wiki_total = db.query(WikiPage).count()

    doc_category_counts = (
        db.query(
            Category.id,
            Category.name,
            func.count(Document.id),
            func.max(Document.created_at),
        )
        .join(Document, Document.category_id == Category.id)
        .filter(Document.status == "completed")
        .group_by(Category.id, Category.name)
        .all()
    )
    uncategorized_count, uncategorized_latest = (
        db.query(func.count(Document.id), func.max(Document.created_at))
        .filter(Document.status == "completed")
        .filter(Document.category_id.is_(None))
        .one()
    )
    doc_distribution = [
        {"name": name, "count": int(count), "latest_created_at": latest_created_at}
        for _, name, count, latest_created_at in doc_category_counts
    ]
    if uncategorized_count:
        doc_distribution.append(
            {
                "name": "未分类",
                "count": int(uncategorized_count),
                "latest_created_at": uncategorized_latest,
            }
        )

    doc_distribution.sort(
        key=lambda item: (
            item["latest_created_at"] is not None,
            item["latest_created_at"],
            item["count"],
        ),
        reverse=True,
    )
    if len(doc_distribution) > 8:
        other_count = sum(item["count"] for item in doc_distribution[8:])
        doc_distribution = doc_distribution[:8] + [{"name": "其他", "count": other_count}]
    else:
        doc_distribution = [
            {"name": item["name"], "count": item["count"]}
            for item in doc_distribution
        ]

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
        "categories": {"total": categories_total},
        "wiki": {"total": wiki_total},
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
    outlines_total, outlines_completed = db.query(
        func.count(TestCaseOutline.id),
        func.count(TestCaseOutline.id).filter(TestCaseOutline.status == "completed"),
    ).one()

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
    skills_total = (
        db.query(TestCaseSkill)
        .filter(TestCaseSkill.is_active == True)
        .filter(TestCaseSkill.visibility.in_(PUBLIC_VIS))
        .count()
    )
    recent_skills = (
        db.query(TestCaseSkill)
        .filter(TestCaseSkill.is_active == True)
        .filter(TestCaseSkill.visibility.in_(PUBLIC_VIS))
        .order_by(TestCaseSkill.created_at.desc())
        .limit(5)
        .all()
    )

    tc_total, tc_approved, tc_rejected = db.query(
        func.count(TestCase.id),
        func.count(TestCase.id).filter(TestCase.approval_status == "approved"),
        func.count(TestCase.id).filter(TestCase.approval_status == "rejected"),
    ).one()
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
        "skills": {"public_total": skills_total},
        "recent_rules": [
            {
                "id": r.id,
                "name": r.name,
                "visibility": r.visibility,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recent_rules
        ],
        "recent_skills": [
            {
                "id": skill.id,
                "name": skill.name,
                "category": skill.category,
                "visibility": skill.visibility,
                "created_at": skill.created_at.isoformat() if skill.created_at else None,
            }
            for skill in recent_skills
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
