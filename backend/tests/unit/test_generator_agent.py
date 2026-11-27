import json
from unittest.mock import MagicMock

from app.agents.generator_agent import GeneratorAgent
from app.agents.state import ReviewReport, ScenePlan, TestCaseGenerationState
from app.db.models import TestCaseSkill


def _generated_case(index):
    return {
        "title": f"case-{index}",
        "expected_result": f"result-{index}",
        "steps": [{"step_no": 1, "action": f"action-{index}"}],
        "scene_index": 0,
    }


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
    assert '"review_suggestions": "请补充边界场景"' in captured_extra.get(1, "")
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


def test_generator_reports_progress_after_each_scene(monkeypatch, db_session):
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

    snapshots = []
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}, {"scene": "B"}],
    )
    agent = GeneratorAgent(
        db=db_session,
        on_scene_completed=lambda current: snapshots.append(
            (
                sum(1 for cases in current.cases.values() if cases),
                sum(len(cases) for cases in current.cases.values()),
            )
        ),
    )

    agent.run(state, attempt=0)

    assert snapshots == [(1, 1), (2, 2)]


def test_generator_continues_when_progress_reporting_fails(monkeypatch, db_session):
    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        lambda *args, scene_index=0, **kwargs: [
            {
                "title": f"用例-{scene_index}",
                "expected_result": "系统提示成功",
                "steps": [{"step_no": 1, "action": "操作"}],
                "scene_index": scene_index,
            }
        ],
    )

    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    agent = GeneratorAgent(
        db=db_session,
        on_scene_completed=lambda current: (_ for _ in ()).throw(RuntimeError("进度保存失败")),
    )

    result = agent.run(state, attempt=0)

    assert len(result.cases[0]) == 1


def test_generator_counts_an_empty_scene_result_as_processed(monkeypatch, db_session):
    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        lambda *args, **kwargs: [],
    )

    snapshots = []
    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    agent = GeneratorAgent(
        db=db_session,
        on_scene_completed=lambda current: snapshots.append(len(current.processed_scene_indices)),
    )

    result = agent.run(state, attempt=0)

    assert snapshots == [1]
    assert result.processed_scene_indices == {0}


def test_generator_caps_fallback_results_at_three(monkeypatch, db_session):
    observed_limits = []

    def fake_generate(*args, max_cases_per_scene=None, **kwargs):
        observed_limits.append(max_cases_per_scene)
        return [_generated_case(index) for index in range(4)]

    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        fake_generate,
    )
    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    state.plan[0] = ScenePlan(scene_index=0, target_count=None, max_count=3)

    result = GeneratorAgent(db=db_session).run(state)

    assert observed_limits == [3]
    assert len(result.cases[0]) == 3
    assert result.count_diagnostics["filtered_total"] == 1
    assert result.count_diagnostics.get("missing_items", []) == []


def test_generator_accepts_fewer_than_fallback_maximum(monkeypatch, db_session):
    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        lambda *args, **kwargs: [_generated_case(0)],
    )
    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    state.plan[0] = ScenePlan(scene_index=0, target_count=None, max_count=3)

    result = GeneratorAgent(db=db_session).run(state)

    assert len(result.cases[0]) == 1
    assert result.count_diagnostics.get("missing_items", []) == []


def test_generator_retry_failure_preserves_previous_cases(monkeypatch, db_session):
    def failed_generate(*args, **kwargs):
        raise RuntimeError("upstream timeout")

    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry",
        failed_generate,
    )
    previous_cases = [_generated_case(0)]
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}],
        cases={0: previous_cases},
        reviews={0: ReviewReport(scene_index=0, passed=False)},
    )

    result = GeneratorAgent(db=db_session).run(state, attempt=1)

    assert result.cases[0] == previous_cases


def test_generator_empty_replacement_preserves_previous_cases(monkeypatch, db_session):
    monkeypatch.setattr("app.agents.generator_agent._generate_test_case_with_retry", lambda *args, **kwargs: [])
    original = [_generated_case(0), _generated_case(1)]
    state = TestCaseGenerationState(
        outline_id=1, scenes=[{"scene": "A"}], cases={0: original},
        reviews={0: ReviewReport(scene_index=0, passed=False, replace_case_indices=[1], additional_count=1)},
        plan={0: ScenePlan(scene_index=0, target_count=2, max_count=2)},
    )
    result = GeneratorAgent(db=db_session).run(state, attempt=1)
    assert result.cases[0] == original


def test_generator_retry_preserves_good_cases_and_replaces_selected_case(monkeypatch, db_session):
    def generate_replacement(*args, extra_instruction, **kwargs):
        retry = json.loads(extra_instruction.split("RETRY INSTRUCTION:\n", 1)[1])
        assert [(case["title"], case["expected_result"]) for case in retry["kept_cases"]] == [
            ("case-0", "result-0"),
        ]
        assert [(case["index"], case["title"]) for case in retry["cases_to_replace"]] == [(1, "case-1")]
        return [{
            **_generated_case(2),
            "title": "boundary-case",
        }]

    monkeypatch.setattr(
        "app.agents.generator_agent._generate_test_case_with_retry", generate_replacement
    )
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}],
        cases={0: [_generated_case(0), _generated_case(1)]},
        reviews={0: ReviewReport(
            scene_index=0,
            passed=False,
            missing_required_items=["coverage:boundary"],
            replace_case_indices=[1],
            additional_count=1,
        )},
        plan={0: ScenePlan(scene_index=0, target_count=2, max_count=3)},
    )

    result = GeneratorAgent(db=db_session).run(state, attempt=1)

    assert [case["title"] for case in result.cases[0]] == ["case-0", "boundary-case"]


def test_generator_loads_only_scene_matched_skill_markdown(monkeypatch, db_session):
    first = TestCaseSkill(name="first", content="# FIRST ONLY", category="general", visibility="public")
    second = TestCaseSkill(name="second", content="# SECOND ONLY", category="general", visibility="public")
    db_session.add_all([first, second])
    db_session.commit()
    captured = {}

    def fake_generate(*args, scene_index=0, skills_content="", **kwargs):
        captured[scene_index] = skills_content
        return [_generated_case(scene_index)]

    monkeypatch.setattr("app.agents.generator_agent._generate_test_case_with_retry", fake_generate)
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}, {"scene": "B"}],
        effective_scene_skills={
            0: {"skill_ids": [first.id], "checks": [], "retrieval": {}},
            1: {"skill_ids": [second.id], "checks": [], "retrieval": {}},
        },
    )

    GeneratorAgent(db=db_session).run(state)

    assert "FIRST ONLY" in captured[0] and "SECOND ONLY" not in captured[0]
    assert "SECOND ONLY" in captured[1] and "FIRST ONLY" not in captured[1]
