from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.security import get_password_hash
from app.db.models import User, Role
from app.schemas.user import UserCreate, UserUpdate, UserList, UserOut


def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()


def get_user_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username).first()


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()


def create_user(db: Session, user_in: UserCreate) -> User:
    if get_user_by_username(db, user_in.username):
        raise ValueError("用户名已存在")
    if user_in.email and get_user_by_email(db, user_in.email):
        raise ValueError("邮箱已存在")

    db_user = User(
        username=user_in.username,
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=get_password_hash(user_in.password),
        role_id=user_in.role_id,
        is_active=user_in.is_active,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


def update_user(db: Session, db_user: User, user_in: UserUpdate) -> User:
    if user_in.email and user_in.email != db_user.email:
            if get_user_by_email(db, user_in.email):
                raise ValueError("邮箱已存在")

    update_data = user_in.model_dump(exclude_unset=True)
    if "password" in update_data and update_data["password"]:
        update_data["hashed_password"] = get_password_hash(update_data.pop("password"))

    for field, value in update_data.items():
        setattr(db_user, field, value)

    db.commit()
    db.refresh(db_user)
    return db_user


def delete_user(db: Session, user_id: int) -> bool:
    user = get_user_by_id(db, user_id)
    if not user:
        return False
    db.delete(user)
    db.commit()
    return True


def list_users(db: Session, skip: int = 0, limit: int = 20, keyword: Optional[str] = None) -> UserList:
    query = db.query(User)
    if keyword:
        query = query.filter(
            (User.username.ilike(f"%{keyword}%")) |
            (User.full_name.ilike(f"%{keyword}%")) |
            (User.email.ilike(f"%{keyword}%"))
        )
    total = query.count()
    items = query.offset(skip).limit(limit).all()
    return UserList(total=total, items=[UserOut.model_validate(u) for u in items])
