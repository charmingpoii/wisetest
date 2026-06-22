from typing import Optional, List
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.db.models import User, Role, Permission, RolePermission

security_bearer = HTTPBearer(auto_error=False)


class PermissionDenied(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足，无法访问该资源"
        )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: Session = Depends(get_db)
) -> User:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭证无效或已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id: Optional[int] = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭证无效",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="用户已被禁用")
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


def check_permission(*required_perms: str):
    """
    Dependency factory to check if current user has required permissions.
    Usage: Depends(check_permission("user:create", "user:update"))
    """
    def permission_checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
    ) -> User:
        if not required_perms:
            return current_user

        # Super admin bypass
        if current_user.role and current_user.role.is_system and current_user.role.name == "super_admin":
            return current_user

        user_perms = get_user_permissions(db, current_user.id)
        user_perm_codes = {p.code for p in user_perms}

        if not any(req in user_perm_codes for req in required_perms):
            raise PermissionDenied()
        return current_user
    return permission_checker


def get_user_permissions(db: Session, user_id: int) -> List[Permission]:
    """Get all permissions for a user via their role."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.role_id:
        return []
    permissions = (
        db.query(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .filter(RolePermission.role_id == user.role_id)
        .all()
    )
    return permissions


def get_user_menu_permissions(db: Session, user_id: int) -> List[Permission]:
    """Get menu-related permissions for frontend rendering."""
    perms = get_user_permissions(db, user_id)
    return [p for p in perms if p.menu_id is not None]
