"""LLM 调用用量记录与成本估算服务。"""
import time
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.core.logging import LOGGER as logger
from app.core.config import settings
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
        model_name = model or settings.LLM_MODEL
        cost = estimate_cost(input_tokens, output_tokens, model_name)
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
    except Exception as e:
        db.rollback()
        # 用量记录失败不应阻断主流程
        logger.info(f"[LLM_USAGE] failed to record usage: {e}")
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

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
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
