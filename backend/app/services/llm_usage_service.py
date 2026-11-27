"""LLM 调用用量记录与成本估算服务。"""
import time
from datetime import timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.logging import LOGGER as logger
from app.core.config import settings
from app.core.time import utc_now
from app.db.models import LLMUsage


def _get_cost_per_1k(model: str, is_input: bool) -> float:
    """获取模型每 1K token 的估算成本（USD）。

    当前按主模型统一配置；后续可扩展为按模型名映射。
    """
    if is_input:
        return float(getattr(settings, "LLM_COST_PER_1K_INPUT_TOKENS", 0.0))
    return float(getattr(settings, "LLM_COST_PER_1K_OUTPUT_TOKENS", 0.0))


def estimate_cost(input_tokens: int, output_tokens: int, model: Optional[str] = None) -> int:
    """估算成本，返回百万分之一美元（integer，避免浮点）。"""
    model = model or settings.LLM_MODEL
    input_cost = input_tokens * _get_cost_per_1k(model, True) / 1000
    output_cost = output_tokens * _get_cost_per_1k(model, False) / 1000
    # 转换为百万分之一美元（1 USD = 1_000_000）
    return int(round((input_cost + output_cost) * 1_000_000))


def _extract_usage(response) -> tuple[int, int, int]:
    """从 LangChain / OpenAI 响应中提取 token 用量。"""
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0

    if response is None:
        return input_tokens, output_tokens, total_tokens

    # LangChain response_metadata.usage
    metadata = getattr(response, "response_metadata", {}) or {}
    usage = metadata.get("usage") or metadata.get("token_usage") or {}
    if usage:
        input_tokens = usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0) or 0
        output_tokens = usage.get("completion_tokens", 0) or usage.get("output_tokens", 0) or 0
        total_tokens = usage.get("total_tokens", 0) or (input_tokens + output_tokens)
        return input_tokens, output_tokens, total_tokens

    usage_metadata = getattr(response, "usage_metadata", {}) or {}
    if usage_metadata:
        input_tokens = usage_metadata.get("input_tokens", 0) or usage_metadata.get("prompt_tokens", 0) or 0
        output_tokens = usage_metadata.get("output_tokens", 0) or usage_metadata.get("completion_tokens", 0) or 0
        total_tokens = usage_metadata.get("total_tokens", 0) or (input_tokens + output_tokens)
        return input_tokens, output_tokens, total_tokens

    # OpenAI raw response usage
    raw = getattr(response, "usage", None)
    if raw:
        input_tokens = getattr(raw, "prompt_tokens", 0) or getattr(raw, "input_tokens", 0) or 0
        output_tokens = getattr(raw, "completion_tokens", 0) or getattr(raw, "output_tokens", 0) or 0
        total_tokens = getattr(raw, "total_tokens", 0) or (input_tokens + output_tokens)

    return input_tokens, output_tokens, total_tokens


def record_llm_usage(
    db: Session,
    outline_id: Optional[int],
    scene_index: Optional[int],
    request_type: str,
    response,
    model: Optional[str] = None,
    latency_ms: int = 0,
    error: Optional[Exception] = None,
) -> Optional[LLMUsage]:
    """记录一次 LLM 调用的用量与耗时。"""
    if not db:
        return None
    try:
        input_tokens, output_tokens, total_tokens = _extract_usage(response)
        from app.services.model_runtime import current_model, uses_custom_model
        model_name = model or current_model()
        cost = estimate_cost(input_tokens, output_tokens, model_name) if model_name == settings.LLM_MODEL and not uses_custom_model() else None
        usage = LLMUsage(
            outline_id=outline_id,
            scene_index=scene_index,
            request_type=request_type,
            model=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            cost_usd=cost,
            status="error" if error else "success",
            error_message=str(error) if error else None,
        )
        db.add(usage)
        db.commit()
        return usage
    except Exception as exc:
        db.rollback()
        logger.info(f"[LLM_USAGE] failed to record usage: {exc}")
        return None


def unwrap_structured_response(response):
    """Return parsed structured data and the provider response carrying usage metadata."""
    if isinstance(response, dict) and "parsed" in response and "raw" in response:
        return response.get("parsed"), response.get("raw")
    return response, response


def record_outline_llm_usage(
    outline_id: int,
    scene_index: Optional[int],
    request_type: str,
    response,
    latency_ms: int,
    error: Optional[Exception] = None,
) -> Optional[LLMUsage]:
    """Persist one agent invocation without sharing the worker's main DB session."""
    try:
        from app.db.session import SessionLocal

        with SessionLocal() as usage_db:
            return record_llm_usage(
                usage_db,
                outline_id=outline_id,
                scene_index=scene_index,
                request_type=request_type,
                response=response,
                latency_ms=latency_ms,
                error=error,
            )
    except Exception as exc:
        logger.info(f"[LLM_USAGE] failed to record {request_type}: {exc}")
        return None

def get_outline_usage_summary(db: Session, outline_id: int) -> dict:
    """统计某次大纲生成的总用量和成本。"""
    rows = db.query(LLMUsage).filter(LLMUsage.outline_id == outline_id).all()
    return {
        "total_tokens": sum(u.total_tokens for u in rows),
        "input_tokens": sum(u.input_tokens for u in rows),
        "output_tokens": sum(u.output_tokens for u in rows),
        "cost_usd": sum(u.cost_usd or 0 for u in rows),
        "calls": len(rows),
        "latency_ms": sum(u.latency_ms for u in rows),
    }


def get_outlines_usage_summaries(db: Session, outline_ids: list[int]) -> dict[int, dict]:
    """Aggregate LLM usage for a page of outlines in one query."""
    if not outline_ids:
        return {}
    rows = (
        db.query(
            LLMUsage.outline_id,
            func.coalesce(func.sum(LLMUsage.total_tokens), 0),
            func.coalesce(func.sum(LLMUsage.cost_usd), 0),
        )
        .filter(LLMUsage.outline_id.in_(outline_ids))
        .group_by(LLMUsage.outline_id)
        .all()
    )
    return {
        outline_id: {"total_tokens": int(total_tokens or 0), "cost_usd": int(cost_usd or 0)}
        for outline_id, total_tokens, cost_usd in rows
    }


def check_outline_budget(db: Session, outline_id: int, max_tokens: Optional[int] = None) -> tuple[bool, int]:
    """检查某次大纲生成是否已超出 token 预算。

    返回 (是否超限, 已用 token)。
    """
    if max_tokens is None:
        max_tokens = int(getattr(settings, "LLM_MAX_TOKENS_PER_OUTLINE", 0) or 0)
    if max_tokens <= 0:
        return False, 0

    used = (
        db.query(LLMUsage)
        .filter(LLMUsage.outline_id == outline_id)
        .with_entities(LLMUsage.total_tokens)
        .all()
    )
    total_used = sum(t for (t,) in used)
    return total_used >= max_tokens, total_used


def check_user_daily_budget(
    db: Session,
    user_id: int,
    max_cost_usd: Optional[int] = None,
) -> tuple[bool, int]:
    """检查用户当日是否已超出成本预算。

    返回 (是否超限, 当日已用成本，单位百万分之一美元)。
    """
    if max_cost_usd is None:
        max_cost_usd = int(getattr(settings, "LLM_MAX_DAILY_COST_PER_USER_USD", 0) or 0)
    if max_cost_usd <= 0:
        return False, 0

    today_start = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    used = (
        db.query(LLMUsage)
        .filter(LLMUsage.created_at >= today_start)
        .filter(LLMUsage.cost_usd.isnot(None))
        .with_entities(LLMUsage.cost_usd)
        .all()
    )
    # TODO: 当 LLMUsage 关联 user_id 后按 user_id 过滤；目前按全平台统计
    total_cost = sum(c or 0 for (c,) in used)
    return total_cost >= max_cost_usd, total_cost
