from unittest.mock import MagicMock

from app.agents.generator_agent import GeneratorAgent
from app.agents.state import ReviewReport, ScenePlan, TestCaseGenerationState


def test_generator_uses_plan_and_review_suggestions(monkeypatch, db_session):
    captured_extra = {}

    def fake_generate(
        scene,
        requirement=None,
        iteration_version=None,
        module=None,
        supplement=None,
        knowledge_context=None,
        rules_content="",
        skills_content="",
        scene_index=0,
        scene_count=1,
        max_cases_per_scene=None,
        max_retries=2,
        extra_instruction=None,
        outline_id=None,
    ):
        captured_extra[scene_index] = extra_instruction
        return [
            {
                "title": f"用例-{scene_index}",
                "expected_result": "系统提示成功",
                "steps": [{"step_no": 1, "action": "操作"}],
                "scene_index": scene_index,
            }
        ]

    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        fake_generate,
    )

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "登录"}, {"scene": "注册"}],
        supplement="",
    )
    state.plan[0] = ScenePlan(scene_index=0, target_count=2)
    state.reviews[1] = ReviewReport(
        scene_index=1,
        passed=False,
        suggestions="请补充边界场景",
    )

    agent = GeneratorAgent(db=db_session)
    state = agent.run(state, attempt=1)

    # attempt=1 只重试未通过的 scene 1
    assert 0 not in captured_extra
    assert captured_extra.get(1) == "请补充边界场景"
    assert len(state.cases[1]) == 1


def test_generator_first_attempt_generates_all_scenes(monkeypatch, db_session):
    def fake_generate(*args, scene_index=0, **kwargs):
        return [
            {
                "title": f"用例-{scene_index}",
                "expected_result": "系统提示成功",
                "steps": [{"step_no": 1, "action": "操作"}],
                "scene_index": scene_index,
            }
        ]

    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        fake_generate,
    )

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}, {"scene": "B"}],
    )
    agent = GeneratorAgent(db=db_session)
    state = agent.run(state, attempt=0)

    assert len(state.cases) == 2
    assert len(state.cases[0]) == 1
    assert len(state.cases[1]) == 1
