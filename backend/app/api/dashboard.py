from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.db.models import User, Document, ChatHistory, TestCaseOutline, TestCaseRuleTemplate, Category

router = APIRouter(prefix="/dashboard", tags=["系统看板"])


@router.get("/stats")
def dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """聚合看板统计数据，所有登录用户均可访问。"""
    # 文档统计
    docs_total = db.query(Document).count()
    docs_completed = db.query(Document).filter(Document.status == "completed").count()

    # 用户总数
    users_total = db.query(User).count()

    # 当前用户的对话次数
    chats_total = db.query(ChatHistory).filter(ChatHistory.user_id == current_user.id).count()

    # 测试大纲统计
    outlines_total = db.query(TestCaseOutline).count()
    outlines_completed = db.query(TestCaseOutline).filter(TestCaseOutline.status == "completed").count()

    # 公开规则统计（public + system，所有人可见）
    PUBLIC_VIS = ["public", "system"]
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

    # 文档目录分布（饼图）：按分类统计，仅已完成文档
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

    # 最近 7 天使用趋势（折线图）：每日对话次数 + 每日新增文档数
    today = datetime.utcnow().date()
    dates = [today - timedelta(days=i) for i in range(6, -1, -1)]
    trend = []
    for d in dates:
        start = datetime(d.year, d.month, d.day)
        end = start + timedelta(days=1)
        chats_daily = (
            db.query(ChatHistory)
            .filter(ChatHistory.created_at >= start)
            .filter(ChatHistory.created_at < end)
            .count()
        )
        docs_daily = (
            db.query(Document)
            .filter(Document.created_at >= start)
            .filter(Document.created_at < end)
            .count()
        )
        outlines_daily = (
            db.query(TestCaseOutline)
            .filter(TestCaseOutline.created_at >= start)
            .filter(TestCaseOutline.created_at < end)
            .count()
        )
        trend.append({"date": d.isoformat(), "chats": chats_daily, "docs": docs_daily, "testcases": outlines_daily})

    # 最近上传的文档
    recent_docs = (
        db.query(Document)
        .order_by(Document.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "code": 200,
        "data": {
            "documents": {
                "total": docs_total,
                "completed": docs_completed,
            },
            "users": {
                "total": users_total,
            },
            "chats": {
                "total": chats_total,
            },
            "outlines": {
                "total": outlines_total,
                "completed": outlines_completed,
            },
            "rules": {
                "public_total": rules_total,
            },
            "recent_rules": [
                {
                    "id": r.id,
                    "name": r.name,
                    "visibility": r.visibility,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in recent_rules
            ],
            "doc_distribution": [
                {"name": name, "count": count}
                for name, count in doc_category_counts
            ] + ([{"name": "未分类", "count": uncategorized}] if uncategorized else []),
            "trend": trend,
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
    }
