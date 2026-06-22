from typing import Optional, List
from sqlalchemy.orm import Session

from app.db.models import Role, Permission, RolePermission, Menu
from app.schemas.role import RoleCreate, RoleUpdate, RoleOut, RoleList, PermissionOut


def get_role_by_id(db: Session, role_id: int) -> Optional[Role]:
    return db.query(Role).filter(Role.id == role_id).first()


def get_role_by_name(db: Session, name: str) -> Optional[Role]:
    return db.query(Role).filter(Role.name == name).first()


def create_role(db: Session, role_in: RoleCreate) -> Role:
    if get_role_by_name(db, role_in.name):
        raise ValueError("角色名称已存在")

    db_role = Role(
        name=role_in.name,
        description=role_in.description,
    )
    db.add(db_role)
    db.commit()
    db.refresh(db_role)

    # Assign permissions
    if role_in.permission_ids:
        perms = db.query(Permission).filter(Permission.id.in_(role_in.permission_ids)).all()
        db_role.permissions.extend(perms)
        db.commit()
        db.refresh(db_role)

    return db_role


def update_role(db: Session, db_role: Role, role_in: RoleUpdate) -> Role:
    if role_in.name and role_in.name != db_role.name:
        if get_role_by_name(db, role_in.name):
            raise ValueError("角色名称已存在")
        db_role.name = role_in.name
    if role_in.description is not None:
        db_role.description = role_in.description

    # Update permissions
    if role_in.permission_ids is not None:
        db_role.permissions = []
        db.commit()
        perms = db.query(Permission).filter(Permission.id.in_(role_in.permission_ids)).all()
        db_role.permissions.extend(perms)

    db.commit()
    db.refresh(db_role)
    return db_role


def delete_role(db: Session, role_id: int) -> bool:
    role = get_role_by_id(db, role_id)
    if not role or role.is_system:
        return False
    db.delete(role)
    db.commit()
    return True


def list_roles(db: Session, skip: int = 0, limit: int = 100) -> RoleList:
    total = db.query(Role).count()
    items = db.query(Role).offset(skip).limit(limit).all()
    return RoleList(total=total, items=[RoleOut.model_validate(r) for r in items])


# Permission & Menu services

def get_permission_by_id(db: Session, perm_id: int) -> Optional[Permission]:
    return db.query(Permission).filter(Permission.id == perm_id).first()


def list_permissions(db: Session) -> List[Permission]:
    return db.query(Permission).all()


def get_menu_by_id(db: Session, menu_id: int) -> Optional[Menu]:
    return db.query(Menu).filter(Menu.id == menu_id).first()


def create_menu(db: Session, menu_data: dict) -> Menu:
    db_menu = Menu(**menu_data)
    db.add(db_menu)
    db.commit()
    db.refresh(db_menu)
    return db_menu


def update_menu(db: Session, db_menu: Menu, menu_data: dict) -> Menu:
    for k, v in menu_data.items():
        if v is not None:
            setattr(db_menu, k, v)
    db.commit()
    db.refresh(db_menu)
    return db_menu


def delete_menu(db: Session, menu_id: int) -> bool:
    menu = get_menu_by_id(db, menu_id)
    if not menu:
        return False
    db.delete(menu)
    db.commit()
    return True


def build_menu_tree(menus: List[Menu], parent_id: Optional[int] = None) -> List[dict]:
    tree = []
    for menu in menus:
        if menu.parent_id == parent_id:
            node = {
                "id": menu.id,
                "name": menu.name,
                "path": menu.path,
                "component": menu.component,
                "icon": menu.icon,
                "parent_id": menu.parent_id,
                "sort_order": menu.sort_order,
                "is_visible": menu.is_visible,
                "children": build_menu_tree(menus, menu.id),
                "permissions": [
                    {"id": p.id, "code": p.code, "name": p.name, "action": p.action}
                    for p in menu.permissions
                ] if menu.permissions else []
            }
            tree.append(node)
    return sorted(tree, key=lambda x: x["sort_order"])
