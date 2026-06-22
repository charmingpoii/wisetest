from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.db.models import User
from app.schemas.role import RoleCreate, RoleUpdate, RoleOut, RoleAssignPermission
from app.services.role_service import (
    create_role, update_role, delete_role, list_roles,
    get_role_by_id, get_permission_by_id, get_menu_by_id,
    create_menu, update_menu, delete_menu, list_permissions,
    build_menu_tree
)
from app.db.models import Menu, Permission

router = APIRouter(prefix="/roles", tags=["角色与权限"])


# === Roles ===

@router.get("")
def get_roles(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:view"))
):
    result = list_roles(db, skip=skip, limit=limit)
    return {"code": 200, "data": {"total": result.total, "items": [r.model_dump() for r in result.items]}}


@router.post("")
def create_role_api(
    role_in: RoleCreate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:create"))
):
    try:
        role = create_role(db, role_in)
        return {"code": 200, "message": "创建成功", "data": RoleOut.model_validate(role).model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# === Permissions & Menus (must be before /{role_id}) ===

@router.get("/permissions/list")
def get_permissions(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:view"))
):
    perms = list_permissions(db)
    return {"code": 200, "data": [{"id": p.id, "code": p.code, "name": p.name, "action": p.action, "menu_id": p.menu_id, "menu_name": p.menu.name if p.menu else None} for p in perms]}


@router.get("/menus/tree")
def get_menu_tree(
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:view"))
):
    menus = db.query(Menu).all()
    tree = build_menu_tree(menus)
    return {"code": 200, "data": tree}


@router.post("/menus")
def create_menu_api(
    menu_data: dict,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:create"))
):
    menu = create_menu(db, menu_data)
    return {"code": 200, "message": "创建成功", "data": {
        "id": menu.id, "name": menu.name, "path": menu.path, "parent_id": menu.parent_id
    }}


@router.put("/menus/{menu_id}")
def update_menu_api(
    menu_id: int,
    menu_data: dict,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:update"))
):
    menu = get_menu_by_id(db, menu_id)
    if not menu:
        raise HTTPException(status_code=404, detail="菜单不存在")
    updated = update_menu(db, menu, menu_data)
    return {"code": 200, "message": "更新成功", "data": {
        "id": updated.id, "name": updated.name, "path": updated.path
    }}


@router.delete("/menus/{menu_id}")
def delete_menu_api(
    menu_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:delete"))
):
    if delete_menu(db, menu_id):
        return {"code": 200, "message": "删除成功"}
    raise HTTPException(status_code=404, detail="菜单不存在")


# === Role detail routes ===

@router.get("/{role_id}")
def get_role(
    role_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:view"))
):
    role = get_role_by_id(db, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    return {"code": 200, "data": RoleOut.model_validate(role).model_dump()}


@router.put("/{role_id}")
def update_role_api(
    role_id: int,
    role_in: RoleUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:update"))
):
    role = get_role_by_id(db, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    if role.is_system and role_in.permission_ids is not None:
        # Allow updating system role permissions but not name
        pass
    try:
        updated = update_role(db, role, role_in)
        return {"code": 200, "message": "更新成功", "data": RoleOut.model_validate(updated).model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{role_id}")
def delete_role_api(
    role_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:delete"))
):
    if delete_role(db, role_id):
        return {"code": 200, "message": "删除成功"}
    raise HTTPException(status_code=400, detail="角色不存在或为系统角色，无法删除")


@router.post("/{role_id}/permissions")
def assign_role_permissions(
    role_id: int,
    data: RoleAssignPermission,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("role:update"))
):
    role = get_role_by_id(db, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="角色不存在")
    from app.schemas.role import RoleUpdate
    updated = update_role(db, role, RoleUpdate(permission_ids=data.permission_ids))
    return {"code": 200, "message": "权限分配成功", "data": RoleOut.model_validate(updated).model_dump()}
