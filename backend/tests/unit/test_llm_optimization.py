"""LLM 优化相关单元测试：用量、成本、grounding、解析错误等。"""
import pytest
from sqlalchemy.orm import Session

from app.services.llm_usage_service import (
    estimate_cost,
    get_outline_usage_summary,
    record_llm_usage,
    unwrap_structured_response,
)
from app.services.testcase_service import (
    _format_parse_error,
    _grounding_score,
    _distribute_scene_budget,
)
from app.db.models import LLMUsage


class FakeUsage:
    prompt_tokens = 100
    completion_tokens = 50
    total_tokens = 150


class FakeResponse:
    def __init__(self):
        self.usage = FakeUsage()
        self.response_metadata = {
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150,
            }
        }


class FakeResponseNoUsage:
    response_metadata = {}
    usage = None


class FakeUsageMetadataResponse:
    usage_metadata = {
        "input_tokens": 60,
        "output_tokens": 40,
        "total_tokens": 100,
    }


def test_format_parse_error_truncated_array():
    err = Exception("json error")
    msg = _format_parse_error("[abc", err)
    assert "截断" in msg
    assert "json error" in msg


def test_format_parse_error_truncated_object():
    err = Exception("json error")
    msg = _format_parse_error('{"a":1', err)
    assert "截断" in msg


def test_format_parse_error_other():
    err = Exception("bad json")
    msg = _format_parse_error("hello world", err)
    assert "无法解析" in msg
    assert "hello world"[:20] in msg


def test_distribute_scene_budget_none():
    assert _distribute_scene_budget(None, 3) == [None, None, None]


def test_distribute_scene_budget_divisible():
    assert _distribute_scene_budget(12, 4) == [3, 3, 3, 3]


def test_distribute_scene_budget_remainder():
    assert _distribute_scene_budget(20, 6) == [4, 4, 3, 3, 3, 3]


def test_distribute_scene_budget_less_than_scenes():
    assert _distribute_scene_budget(3, 5) == [1, 1, 1, 1, 1]


def test_grounding_score_no_knowledge():
    assert _grounding_score({"title": "登录"}, None) == 1.0


def test_grounding_score_with_match():
    knowledge = "用户登录时需要输入用户名和密码"
    case = {"title": "输入正确用户名和密码登录", "expected_result": "登录成功"}
    score = _grounding_score(case, knowledge)
    assert 0 < score <= 1.0


def test_grounding_score_no_match():
    knowledge = "用户登录时需要输入用户名和密码"
    case = {"title": "订单支付", "expected_result": "支付完成"}
    score = _grounding_score(case, knowledge)
    assert score == 0.0


def test_estimate_cost():
    cost = estimate_cost(1000, 500, model="test-model")
    # input: 1000 * 0.001 / 1000 = 0.001; output: 500 * 0.002 / 1000 = 0.001; total = 0.002 USD = 2000 micro-USD
    assert cost == 2000


def test_record_llm_usage_from_response(db_session: Session):
    response = FakeResponse()
    usage = record_llm_usage(
        db_session,
        outline_id=1,
        scene_index=2,
        request_type="generate",
        response=response,
        latency_ms=1200,
    )
    assert usage is not None
    assert usage.input_tokens == 100
    assert usage.output_tokens == 50
    assert usage.total_tokens == 150
    assert usage.outline_id == 1
    assert usage.scene_index == 2
    assert usage.cost_usd > 0


def test_record_llm_usage_no_usage_data(db_session: Session):
    response = FakeResponseNoUsage()
    usage = record_llm_usage(
        db_session,
        outline_id=1,
        scene_index=None,
        request_type="generate",
        response=response,
    )
    assert usage is not None
    assert usage.total_tokens == 0


def test_record_llm_usage_supports_langchain_usage_metadata(db_session: Session):
    usage = record_llm_usage(
        db_session,
        outline_id=1,
        scene_index=None,
        request_type="planner.structured_json",
        response=FakeUsageMetadataResponse(),
    )
    assert usage.total_tokens == 100
    assert usage.cost_usd > 0


def test_unwrap_structured_response_uses_raw_provider_message():
    parsed = object()
    raw = FakeResponse()
    extracted, usage_response = unwrap_structured_response({"parsed": parsed, "raw": raw})
    assert extracted is parsed
    assert usage_response is raw


def test_get_outline_usage_summary(db_session: Session):
    db_session.add(LLMUsage(outline_id=10, request_type="generate", model="m", input_tokens=100, output_tokens=50, total_tokens=150, cost_usd=1000))
    db_session.add(LLMUsage(outline_id=10, request_type="generate", model="m", input_tokens=200, output_tokens=100, total_tokens=300, cost_usd=2000))
    db_session.commit()

    summary = get_outline_usage_summary(db_session, 10)
    assert summary["total_tokens"] == 450
    assert summary["input_tokens"] == 300
    assert summary["output_tokens"] == 150
    assert summary["cost_usd"] == 3000
    assert summary["calls"] == 2
