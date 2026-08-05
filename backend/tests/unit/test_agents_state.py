import pytest

from app.agents.state import (
    AgentLog,
    GenerationConfig,
    ScenePlan,
    TestCaseGenerationState,
)


def test_state_defaults():
    state = TestCaseGenerationState(outline_id=1)
    assert state.outline_id == 1
    assert state.status == "pending"
    assert state.config.max_review_rounds == 2
    assert state.logs == []


def test_add_log():
    state = TestCaseGenerationState(outline_id=1)
    state.add_log("parser", "completed", "parsed 3 scenes", scene_index=0)
    assert len(state.logs) == 1
    log = state.logs[0]
    assert isinstance(log, AgentLog)
    assert log.agent == "parser"
    assert log.event == "completed"
    assert log.scene_index == 0


def test_model_dump_for_db_serializes_datetime():
    state = TestCaseGenerationState(outline_id=1)
    state.add_log("planner", "start")
    state.plan[0] = ScenePlan(scene_index=0, target_count=None, max_count=3)
    data = state.model_dump_for_db()
    assert isinstance(data["logs"][0]["timestamp"], str)
    assert data["plan"]["0"]["target_count"] is None
    assert data["plan"]["0"]["max_count"] == 3


def test_generation_config_override():
    config = GenerationConfig(max_review_rounds=1, enable_planner=False)
    state = TestCaseGenerationState(outline_id=1, config=config)
    assert state.config.max_review_rounds == 1
    assert state.config.enable_planner is False
