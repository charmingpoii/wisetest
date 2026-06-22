from datetime import datetime, date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import check_permission, get_current_user
from app.db.models import User, AuditLog
from app.schemas.audit import AuditLogOut, AuditLogList

router = APIRouter(prefix="/audit-logs", tags=["审计日志"])


@router.get("")
def list_audit_logs(
    action: Optional[str] = Query(None, description="create / update / delete"),
    resource_type: Optional[str] = Query(None, description="资源类型"),
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("audit:view")),
):
    """查询审计日志，仅允许有 audit:view 权限的用户（默认仅 super_admin）。"""
    query = db.query(AuditLog)

    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if start_date:
        query = query.filter(AuditLog.created_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        query = query.filter(AuditLog.created_at <= datetime.combine(end_date, datetime.max.time()))

    total = query.count()
    items = query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [AuditLogOut.model_validate(i).model_dump() for i in items],
        },
    }
