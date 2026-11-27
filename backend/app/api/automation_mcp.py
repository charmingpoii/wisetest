"""Administrator checks for the platform's automation integrations."""

import logging
from datetime import timezone
from threading import Lock

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_active_user
from app.db.models import User, AuditLog
from app.db.session import get_db
from app.services.audit_service import log_audit
from app.services.performance_service import LoadParameters, targets, run_load
from app.services.automation_mcp import AutomationMCP, MCPError


router = APIRouter(prefix="/automation-mcp", tags=["自动化工具"])
logger = logging.getLogger(__name__)
smoke_lock = Lock()


def administrator(user: User = Depends(get_current_active_user)):
    if not user.is_superuser:
        raise HTTPException(403, "自动化工具的连接检查仅向管理员开放")
    return user


@router.get("/settings")
def integration_settings(user: User = Depends(get_current_active_user)):
    try:
        configured_targets = targets()
    except ValueError:
        raise HTTPException(503, "性能测试目标配置无效，请联系部署管理员") from None
    return {"code": 200, "data": {
        "can_check": user.is_superuser,
        "postman_configured": bool(settings.AUTOMATION_POSTMAN_API_KEY),
        "k6_configured": settings.AUTOMATION_K6_ENABLED,
        "load_targets": [{"id": item["id"], "name": item["name"]} for item in configured_targets],
    }}


@router.get("/k6/runs")
def load_history(user: User = Depends(administrator), db: Session = Depends(get_db)):
    rows = db.query(AuditLog).filter(AuditLog.resource_type == "performance_run").order_by(AuditLog.id.desc()).limit(50).all()
    return {"code": 200, "data": {"items": [{"id": row.id, "created_at": row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at,
            "username": row.username, **(row.detail or {})} for row in rows]}}


@router.post("/k6/load-check")
def execute_load(parameters: LoadParameters, request: Request, user: User = Depends(administrator), db: Session = Depends(get_db)):
    if not settings.AUTOMATION_K6_ENABLED:
        raise HTTPException(409, "服务端尚未启用 k6 MCP")
    try:
        target = next((item for item in targets() if item["id"] == parameters.target_id), None)
    except ValueError:
        raise HTTPException(503, "性能测试目标配置无效") from None
    if not target:
        raise HTTPException(400, "此性能测试目标尚未由部署管理员配置")
    if not smoke_lock.acquire(blocking=False):
        raise HTTPException(409, "已有性能测试正在运行")
    try:
        with httpx.Client(timeout=45, follow_redirects=False, trust_env=False) as client:
            mcp = AutomationMCP(client, "http://automation-k6:8080/mcp")
            try:
                mcp.initialize()
                result = run_load(mcp, parameters, target)
            except (httpx.HTTPError, MCPError, ValueError, TypeError):
                log_audit(db, user, "create", "performance_run", resource_name=target["name"],
                          detail={"passed": False, "parameters": parameters.model_dump(), "target": {"id": target["id"], "name": target["name"]}, "error": "性能执行器未返回有效结果"}, request=request)
                raise HTTPException(502, "k6 执行失败，记录已保存，请检查性能服务") from None
            finally:
                mcp.close()
    finally:
        smoke_lock.release()
    log_audit(db, user, "create", "performance_run", resource_name=target["name"], detail=result, request=request)
    return {"code": 200, "data": result}


@router.post("/postman/check")
def check_postman(user: User = Depends(administrator)):
    if not settings.AUTOMATION_POSTMAN_API_KEY:
        raise HTTPException(409, "服务端尚未配置 Postman 凭据")
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        mcp = AutomationMCP(client, "https://mcp.postman.com/minimal", settings.AUTOMATION_POSTMAN_API_KEY)
        try:
            mcp.initialize()
            tool_count = len(mcp.list_tools())
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise HTTPException(502, "Postman 拒绝了服务端凭据，请检查权限") from None
            raise HTTPException(502, "Postman MCP 暂时不可用") from None
        except (httpx.HTTPError, MCPError, ValueError):
            raise HTTPException(502, "Postman MCP 连接检查失败") from None
        finally:
            mcp.close()
    logger.info("Postman MCP connection checked by user %s", user.id)
    return {"code": 200, "data": {"tool_count": tool_count}}


@router.post("/k6/health-smoke")
def run_k6_smoke(user: User = Depends(administrator)):
    if not settings.AUTOMATION_K6_ENABLED:
        raise HTTPException(409, "服务端尚未启用 k6 MCP")
    if not smoke_lock.acquire(blocking=False):
        raise HTTPException(409, "已有性能冒烟正在运行")
    try:
        with httpx.Client(timeout=18, follow_redirects=False, trust_env=False) as client:
            mcp = AutomationMCP(client, "http://automation-k6:8080/mcp")
            try:
                mcp.initialize()
                result = mcp.run_health_smoke()
            except (httpx.HTTPError, MCPError, ValueError):
                raise HTTPException(502, "k6 MCP 执行失败，请检查性能服务") from None
            finally:
                mcp.close()
    finally:
        smoke_lock.release()
    logger.info("k6 health smoke by user %s: passed=%s", user.id, result["success"])
    return {"code": 200, "data": {
        "passed": result["success"],
        "output": str(result.get("stdout") or result.get("summary") or result.get("stderr") or "")[:12000],
    }}
