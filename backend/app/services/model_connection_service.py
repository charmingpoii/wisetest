"""Credential storage and authorization for generation model connections."""
import hashlib
import ipaddress
import json
import os
import re
import socket
from base64 import urlsafe_b64encode
from urllib.parse import urlsplit
import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from app.core.config import settings
from app.db.models import ModelConnection


def cipher():
    return Fernet(urlsafe_b64encode(hashlib.sha256(("model-connection-v1\0" + settings.SECRET_KEY).encode()).digest()))


def normalize_headers(entries):
    headers = {}
    for entry in entries:
        name = entry.name.strip().lower()
        value = entry.value.get_secret_value().strip()
        if (
            not re.fullmatch(r"x-[a-z0-9][a-z0-9-]{0,61}", name)
            or name.startswith(("x-forwarded-", "x-original-", "x-rewrite-", "x-http-method"))
            or name in {"x-real-ip", "x-forwarded"}
            or name in headers
        ):
            raise ValueError("请填写互不重复的供应商 X- 请求头，转发和路由请求头不受支持")
        if not re.fullmatch(r"[ -~]{1,2048}", value):
            raise ValueError("请求头值须为 1 至 2048 个可打印的 ASCII 字符")
        headers[name] = value
    return headers


def connection_credentials(item):
    vault = cipher()
    saved_headers = item.request_headers_encrypted
    return {
        "api_key": vault.decrypt(item.api_key_encrypted.encode()).decode(),
        "request_headers": json.loads(vault.decrypt(saved_headers.encode())) if saved_headers else {},
    }


def upstream_headers(config):
    return {**config.get("request_headers", {}), "Authorization": "Bearer " + config["api_key"]}


def discover_models(base_url, credentials):
    endpoint = validate_endpoint(base_url)
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", endpoint + "/models", headers=upstream_headers(credentials)) as response:
                if response.status_code != 200:
                    raise ValueError(f"模型目录返回 HTTP {response.status_code}，请核对地址和认证")
                content = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    content.extend(chunk)
                    if len(content) > 1024 * 1024:
                        raise ValueError("模型目录太大，请手动填写模型 ID")
            data = json.loads(content)
    except (httpx.HTTPError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("无法读取模型目录，请检查连接或手动填写模型 ID") from None
    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("服务商未返回兼容的模型目录，请手动填写模型 ID")
    models = {
        row["id"] for row in entries
        if isinstance(row, dict) and isinstance(row.get("id"), str)
        and re.fullmatch(r"[!-~]{1,150}", row["id"])
    }
    return sorted(models)[:500]


def validate_endpoint(value):
    url = urlsplit(value.strip().rstrip("/"))
    allowed = {h.strip().lower() for h in os.getenv("MODEL_CONNECTION_ALLOWED_PRIVATE_HOSTS", "").split(",") if h.strip()}
    host = (url.hostname or "").lower()
    if not host or url.username or url.password or url.query or url.fragment or url.scheme not in {"http", "https"}:
        raise ValueError("请输入不含凭据、查询参数的模型基础地址")
    if host not in allowed:
        if url.scheme != "https":
            raise ValueError("公网模型连接必须使用 HTTPS")
        try:
            addresses = socket.getaddrinfo(host, url.port or 443, type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
                raise ValueError("私有模型地址需由部署管理员加入允许列表")
        except socket.gaierror:
            raise ValueError("无法解析模型服务地址") from None
    if url.path.endswith(("/chat/completions", "/responses", "/models")):
        raise ValueError("请填写基础地址，例如 https://example.com/v1，不含具体 API 路径")
    return value.strip().rstrip("/")


def get_connection(db, connection_id, user, *, edit=False):
    item = db.get(ModelConnection, connection_id)
    if not item or (item.owner_id != user.id and (edit or not item.shared)):
        raise HTTPException(404, "模型连接不存在或无权访问")
    return item


def snapshot(db, connection_id, user):
    if connection_id is None:
        return {"connection_id": None, "name": "平台默认 DeepSeek", "model": settings.LLM_MODEL}
    item = get_connection(db, connection_id, user)
    if not item.active or item.checked_revision != item.revision:
        raise HTTPException(400, "请先完成当前模型连接的结构化输出检查")
    return {"connection_id": item.id, "revision": item.revision, "name": item.name, "model": item.model, "base_url": item.base_url, "protocol": item.protocol}


def resolve(db, selected, user):
    if not selected or selected.get("connection_id") is None:
        if selected and selected.get("model") != settings.LLM_MODEL:
            raise ValueError("平台默认模型已变更，请重新提交任务")
        return None
    item = get_connection(db, selected["connection_id"], user)
    if not item.active or item.revision != selected.get("revision") or item.checked_revision != item.revision:
        raise ValueError("模型连接已变更或停用，请重新检查后提交任务")
    return {
        "base_url": item.base_url, "model": item.model, "protocol": item.protocol,
        **connection_credentials(item),
    }
