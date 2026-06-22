from pydantic import BaseModel


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class TokenPayload(BaseModel):
    sub: int | None = None
    exp: int | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: Token
    user: "UserOut"


# 前向引用需要在模块末尾 rebuild
from app.schemas.user import UserOut
LoginResponse.model_rebuild()
