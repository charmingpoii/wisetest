from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.db.models import User, Document, ChatHistory, TestCaseOutline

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
