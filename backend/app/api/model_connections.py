"""Manage personal and administrator-shared generation model connections."""
from typing import Annotated, Literal
from types import SimpleNamespace
import json
import re

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import check_permission
from app.db.models import ModelConnection, User
from app.db.session import get_db
from app.services.model_connection_service import (
    cipher, connection_credentials, discover_models, get_connection,
    normalize_headers, validate_endpoint,
)
from app.services.model_runtime import CompatibleModel

router = APIRouter(prefix="/model-connections", tags=["生成模型"])
actor = check_permission("testcase:create")


class HeaderInput(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=64)]
    value: SecretStr


class ProviderInput(BaseModel):
    base_url: Annotated[str, Field(min_length=1, max_length=500)]
    api_key: SecretStr | None = None
    request_headers: Annotated[list[HeaderInput], Field(max_length=8)] | None = None


class CatalogInput(ProviderInput):
    connection_id: int | None = None


class ConnectionInput(ProviderInput):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    model: Annotated[str, Field(min_length=1, max_length=150)]
    protocol: Literal['chat_completions', 'responses'] | None = None
    shared: bool = False
    active: bool = True


class ProbeOutput(BaseModel):
    ok: bool


def public(item, user):
    return {
        "id": item.id, "name": item.name, "model": item.model,
        "base_url": item.base_url, "protocol": item.protocol, "shared": item.shared, "active": item.active,
        "revision": item.revision, "verified": item.checked_revision == item.revision,
        "editable": item.owner_id == user.id,
        "has_request_headers": bool(item.request_headers_encrypted),
    }


def provider_overrides(payload, item=None):
    endpoint = validate_endpoint(payload.base_url)
    same_endpoint = bool(item and item.base_url == endpoint)
    key = payload.api_key.get_secret_value().strip() if payload.api_key else ""
    if key and not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("API Key 格式无效")
    if not key and not same_endpoint:
        raise ValueError("首次连接或更换接口地址时，请重新填写 API Key")
    headers = normalize_headers(payload.request_headers) if payload.request_headers is not None else None
    if headers is None and not same_endpoint:
        headers = {}
    return endpoint, key, headers


def apply_input(item, payload, user):
    if payload.shared and not user.is_superuser:
        raise HTTPException(403, "仅超级管理员可发布团队模型")
    try:
        endpoint, key, headers = provider_overrides(payload, item)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if not payload.name.strip() or not payload.model.strip():
        raise HTTPException(400, "名称与模型 ID 不能为空")
    item.name, item.base_url, item.model = payload.name.strip(), endpoint, payload.model.strip()
    item.protocol = payload.protocol or item.protocol or 'chat_completions'
    item.shared, item.active = payload.shared, payload.active
    if key:
        item.api_key_encrypted = cipher().encrypt(key.encode()).decode()
    if headers is not None:
        item.request_headers_encrypted = cipher().encrypt(json.dumps(headers).encode()).decode() if headers else None
    item.revision = (item.revision or 0) + 1
    item.checked_revision = None


@router.get("")
def list_connections(db: Session = Depends(get_db), user: User = Depends(actor)):
    items = db.query(ModelConnection).filter(
        or_(ModelConnection.owner_id == user.id, ModelConnection.shared.is_(True))
    ).order_by(ModelConnection.id.desc()).all()
    return {"code": 200, "data": {
        "default": {"id": None, "name": "平台默认 DeepSeek", "model": settings.LLM_MODEL, "available": bool(settings.LLM_API_KEY)},
        "items": [public(item, user) for item in items],
    }}


@router.post("")
def create_connection(payload: ConnectionInput, db: Session = Depends(get_db), user: User = Depends(actor)):
    item = ModelConnection(owner_id=user.id)
    apply_input(item, payload, user)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"code": 200, "data": public(item, user)}


@router.post("/discover")
def discover_catalog(payload: CatalogInput, db: Session = Depends(get_db), user: User = Depends(actor)):
    item = get_connection(db, payload.connection_id, user, edit=True) if payload.connection_id is not None else None
    try:
        endpoint, key, headers = provider_overrides(payload, item)
        credentials = connection_credentials(item) if not key or (headers is None and item.request_headers_encrypted) else {}
        if key:
            credentials["api_key"] = key
        if headers is not None:
            credentials["request_headers"] = headers
        models = discover_models(endpoint, credentials)
    except InvalidToken:
        raise HTTPException(400, "无法读取已保存的凭据，请重新录入") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"code": 200, "data": {"models": models}}


@router.put("/{connection_id}")
def update_connection(connection_id: int, payload: ConnectionInput, db: Session = Depends(get_db), user: User = Depends(actor)):
    item = get_connection(db, connection_id, user, edit=True)
    apply_input(item, payload, user)
    db.commit()
    return {"code": 200, "data": public(item, user)}


@router.post("/{connection_id}/check")
def check_connection(connection_id: int, db: Session = Depends(get_db), user: User = Depends(actor)):
    item = get_connection(db, connection_id, user, edit=True)
    if not item.active:
        raise HTTPException(400, "模型连接已停用")
    revision = item.revision
    try:
        config = {
            "base_url": item.base_url, "model": item.model, "protocol": item.protocol,
            **connection_credentials(item),
        }
        result = CompatibleModel(config, ProbeOutput).invoke([
            SimpleNamespace(type="human", content="Return a JSON object with ok set to true.")
        ])
        if not result.ok:
            raise ValueError("结构化响应未通过检查")
    except Exception:
        raise HTTPException(400, "连接检查失败：请检查服务地址、模型、密钥及 JSON 输出支持；检查会产生少量模型调用") from None
    # A concurrent edit must not get credited with this revision's result.
    changed = db.query(ModelConnection).filter(
        ModelConnection.id == connection_id, ModelConnection.revision == revision,
        ModelConnection.active.is_(True), ModelConnection.owner_id == user.id,
    ).update({ModelConnection.checked_revision: revision}, synchronize_session=False)
    if not changed:
        db.rollback()
        raise HTTPException(409, "检查期间配置已变更，请重新检查")
    db.commit()
    return {"code": 200, "data": {"verified": True, "capability": "structured_json", "revision": revision}}
