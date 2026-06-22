from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.db.models import User
from app.schemas.user import UserCreate, UserUpdate, UserOut
from app.services.user_service import (
    create_user, update_user, delete_user, list_users, get_user_by_id
)

router = APIRouter(prefix="/users", tags=["用户管理"])


@router.get("")
def get_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("user:view"))
):
    result = list_users(db, skip=skip, limit=limit, keyword=keyword)
    return {"code": 200, "data": {"total": result.total, "items": [u.model_dump() for u in result.items]}}


@router.post("")
def create_user_api(
    user_in: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("user:create"))
):
    try:
        user = create_user(db, user_in)
        return {"code": 200, "message": "创建成功", "data": UserOut.model_validate(user).model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{user_id}")
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("user:view"))
):
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"code": 200, "data": UserOut.model_validate(user).model_dump()}


@router.put("/{user_id}")
def update_user_api(
    user_id: int,
    user_in: UserUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("user:update"))
):
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    try:
        updated = update_user(db, user, user_in)
        return {"code": 200, "message": "更新成功", "data": UserOut.model_validate(updated).model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{user_id}")
def delete_user_api(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("user:delete"))
):
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="不能删除自己")
    if delete_user(db, user_id):
        return {"code": 200, "message": "删除成功"}
    raise HTTPException(status_code=404, detail="用户不存在")
