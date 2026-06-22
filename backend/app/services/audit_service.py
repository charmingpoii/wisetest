from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.db.models import AuditLog, User


def log_audit(
    db: Session,
    current_user: Optional[User],
    action: str,
    resource_type: str,
    resource_id: Optional[int] = None,
    resource_name: Optional[str] = None,
    detail: Optional[dict] = None,
    request: Optional[Request] = None,
) -> None:
    """写入一条审计日志。

    Args:
        db: 数据库会话
        current_user: 当前操作用户，未登录可为 None
        action: create / update / delete
        resource_type: 资源类型，如 rule_template / document / testcase
        resource_id: 被操作资源主键
        resource_name: 被操作资源名称快照
        detail: 变更摘要等额外信息
        request: FastAPI 请求对象，用于获取 IP
    """
    ip_address = None
    if request is not None:
        # 优先取 X-Forwarded-For，再取 client.host
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            ip_address = forwarded.split(",")[0].strip()
        else:
            try:
                ip_address = request.client.host if request.client else None
            except Exception:
                ip_address = None

    log = AuditLog(
        user_id=current_user.id if current_user else None,
        username=current_user.username if current_user else None,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_name=resource_name,
        detail=detail,
        ip_address=ip_address,
    )
    db.add(log)
    db.commit()
