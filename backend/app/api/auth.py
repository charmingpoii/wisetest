from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.schemas.auth import LoginRequest
from app.schemas.user import UserOut
from app.services.auth_service import login_user, register_user
from app.services.user_service import get_user_by_username
from app.db.models import User

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login")
def login(login_data: LoginRequest, db: Session = Depends(get_db)):
    try:
        result = login_user(db, login_data.username, login_data.password)
        return {"code": 200, "message": "登录成功", "data": result.model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))


@router.post("/register")
def register(login_data: LoginRequest, db: Session = Depends(get_db)):
    """Simple registration with username/password."""
    if get_user_by_username(db, login_data.username):
        raise HTTPException(status_code=400, detail="用户名已存在")

    from app.schemas.user import UserCreate
    user_in = UserCreate(username=login_data.username, password=login_data.password)
    try:
        user = register_user(db, user_in)
        return {"code": 200, "message": "注册成功", "data": UserOut.model_validate(user).model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {"code": 200, "data": UserOut.model_validate(current_user).model_dump()}


@router.get("/menus")
def get_user_menus(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Get current user's accessible menu tree with permissions."""
    from app.core.dependencies import get_user_menu_permissions
    from app.services.role_service import build_menu_tree
    from app.db.models import Menu

    if current_user.is_superuser or (current_user.role and current_user.role.is_system and current_user.role.name == "super_admin"):
        menus = db.query(Menu).filter(Menu.is_visible == True).all()
    else:
        perms = get_user_menu_permissions(db, current_user.id)
        menu_ids = {p.menu_id for p in perms if p.menu_id}
        # Shared automation pages reuse existing capabilities; a permission
        # belongs to one menu in the schema, so resolve these sibling links here.
        granted_codes = {p.code for p in perms}
        shared_pages = {
            "/auto-test/load": {"auto_test:view"},
            "/auto-test/executions": {"auto_test:view", "ui_test:view"},
            "/auto-test/environments": {"ui_test:environment_manage"},
        }
        allowed_paths = [path for path, codes in shared_pages.items() if codes & granted_codes]
        menu_ids.update(m.id for m in db.query(Menu).filter(Menu.path.in_(allowed_paths), Menu.is_visible.is_(True)).all())
        if not menu_ids:
            return {"code": 200, "data": []}
        # Also include parent menus
        menus = []
        seen = set()
        def add_menu_and_parents(m):
            if m.id in seen:
                return
            seen.add(m.id)
            menus.append(m)
            if m.parent_id:
                parent = db.query(Menu).filter(Menu.id == m.parent_id).first()
                if parent:
                    add_menu_and_parents(parent)

        for m in db.query(Menu).filter(Menu.id.in_(menu_ids)).all():
            add_menu_and_parents(m)

    tree = build_menu_tree(menus)
    return {"code": 200, "data": tree}
