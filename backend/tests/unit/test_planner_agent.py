from unittest.mock import MagicMock

import pytest

from app.agents.planner_agent import PlannerAgent
from app.agents.state import ScenePlan, TestCaseGenerationState


def _make_planner_response(plans):
    """Helper to build a mock structured LLM response."""
    response = MagicMock()
    response.plans = plans
    return response


def test_planner_respects_total_budget(mock_rag_service):
    plans = [
        ScenePlan(scene_index=0, target_count=2),
        ScenePlan(scene_index=1, target_count=1),
    ]
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value=_make_planner_response(plans))
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "登录"}, {"scene": "注册"}],
        supplement="共生成 3 条用例",
    )
    state = PlannerAgent().run(state)

    assert len(state.plan) == 2
    assert sum(p.target_count for p in state.plan.values()) == 3
    assert all(p.coverage_dimensions for p in state.plan.values())


def test_planner_fallback_on_llm_failure(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("LLM error"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}, {"scene": "B"}, {"scene": "C"}],
        supplement="生成 6 条用例",
    )
    state = PlannerAgent().run(state)

    assert len(state.plan) == 3
    assert sum(p.target_count for p in state.plan.values()) == 6
    assert any(log.event == "fallback" for log in state.logs)


def test_planner_no_scenes(mock_rag_service):
    state = TestCaseGenerationState(outline_id=1, scenes=[])
    state = PlannerAgent().run(state)
    assert state.plan == {}
