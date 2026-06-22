from datetime import timedelta
from typing import Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import verify_password, create_access_token, get_password_hash
from app.db.models import User, Role
from app.schemas.auth import LoginResponse
from app.schemas.user import UserCreate, UserOut
from app.services.user_service import get_user_by_username, create_user


def authenticate_user(db: Session, username: str, password: str) -> Optional[User]:
    user = get_user_by_username(db, username)
    if not user:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def login_user(db: Session, username: str, password: str) -> LoginResponse:
    user = authenticate_user(db, username, password)
    if not user:
        raise ValueError("用户名或密码错误")

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": str(user.id), "username": user.username},
        expires_delta=access_token_expires
    )

    # Update last login
    from datetime import datetime
    user.last_login = datetime.utcnow()
    db.commit()

    return LoginResponse(
        token={
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        },
        user=UserOut.model_validate(user)
    )


def register_user(db: Session, user_in: UserCreate) -> User:
    # Default to normal user role if exists
    default_role = db.query(Role).filter(Role.name == "user").first()
    if default_role and not user_in.role_id:
        user_in.role_id = default_role.id

    return create_user(db, user_in)
