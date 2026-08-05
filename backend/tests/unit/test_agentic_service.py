from unittest.mock import MagicMock, patch

from app.agents.state import ReviewReport, TestCaseGenerationState
from app.db.models import TestCase, TestCaseGenerationRun, TestCaseOutline
from app.services.agentic_service import generate_test_cases_agentic


def test_agentic_service_runs_agents_in_order(db_session):
    outline = TestCaseOutline(
        title="测试大纲",
        scenes=[{"scene": "登录"}],
        status="pending",
    )
    db_session.add(outline)
    db_session.commit()
    db_session.refresh(outline)

    with patch("app.services.agentic_service.ParserAgent") as MockParser, \
         patch("app.services.agentic_service.PlannerAgent") as MockPlanner, \
         patch("app.services.agentic_service.RetrieverAgent") as MockRetriever, \
         patch("app.services.agentic_service.GeneratorAgent") as MockGenerator, \
         patch("app.services.agentic_service.ReviewerAgent") as MockReviewer, \
         patch("app.services.agentic_service.FormatterAgent") as MockFormatter:

        state = TestCaseGenerationState(outline_id=outline.id, scenes=[{"scene": "登录"}])
        state.cases[0] = [{"title": "用例", "expected_result": "成功", "steps": [{"step_no": 1, "action": "登录"}]}]
        state.reviews[0] = ReviewReport(scene_index=0, passed=True)

        MockParser.return_value.run.return_value = state
        MockPlanner.return_value.run.return_value = state
        MockRetriever.return_value.run.return_value = state
        MockGenerator.return_value.run.return_value = state
        MockReviewer.return_value.run.return_value = state
        MockFormatter.return_value.run.return_value = state

        final_state = generate_test_cases_agentic(outline.id, db_session)

        assert MockParser.return_value.run.called
        assert MockPlanner.return_value.run.called
        assert MockRetriever.return_value.run.called
        assert MockGenerator.return_value.run.called
        assert MockReviewer.return_value.run.called
        assert MockFormatter.return_value.run.called
        assert final_state.outline_id == outline.id


def test_agentic_service_max_two_review_rounds(db_session):
    outline = TestCaseOutline(
        title="测试大纲",
        scenes=[{"scene": "登录"}],
        status="pending",
    )
    db_session.add(outline)
    db_session.commit()
    db_session.refresh(outline)

    with patch("app.services.agentic_service.ParserAgent") as MockParser, \
         patch("app.services.agentic_service.PlannerAgent") as MockPlanner, \
         patch("app.services.agentic_service.RetrieverAgent") as MockRetriever, \
         patch("app.services.agentic_service.GeneratorAgent") as MockGenerator, \
         patch("app.services.agentic_service.ReviewerAgent") as MockReviewer, \
         patch("app.services.agentic_service.FormatterAgent") as MockFormatter:

        state = TestCaseGenerationState(outline_id=outline.id, scenes=[{"scene": "登录"}])
        state.cases[0] = [{"title": "用例", "expected_result": "成功", "steps": [{"step_no": 1, "action": "登录"}]}]
        state.reviews[0] = ReviewReport(scene_index=0, passed=False)

        MockParser.return_value.run.return_value = state
        MockPlanner.return_value.run.return_value = state
        MockRetriever.return_value.run.return_value = state
        MockGenerator.return_value.run.return_value = state
        MockReviewer.return_value.run.return_value = state
        MockFormatter.return_value.run.return_value = state

        generate_test_cases_agentic(outline.id, db_session, max_review_rounds=2)

        # 初始 1 次生成 + 2 轮重试 = 3 次 Generator, 3 次 Reviewer
        assert MockGenerator.return_value.run.call_count == 3
        assert MockReviewer.return_value.run.call_count == 3


def test_agentic_service_preserves_one_case_per_scene_during_global_dedup(db_session, monkeypatch, tmp_path):
    outline = TestCaseOutline(
        title="测试大纲",
        scenes=[{"scene": "登录"}, {"scene": "再次登录"}],
        status="pending",
    )
    db_session.add(outline)
    db_session.commit()
    db_session.refresh(outline)

    def parser_run(state):
        state.status = "parsing"
        state.scenes = outline.scenes
        return state

    def generator_run(state, attempt=0):
        state.status = "generating"
        duplicate = {
            "title": "正确密码登录",
            "module": "认证",
            "requirement": "用户登录",
            "priority": "高",
            "steps": [{"step_no": 1, "action": "输入正确账号密码"}],
            "expected_result": "系统进入首页",
        }
        state.cases = {0: [duplicate.copy()], 1: [duplicate.copy()]}
        return state

    monkeypatch.setattr("app.services.agentic_service.ParserAgent.run", lambda self, state: parser_run(state))
    monkeypatch.setattr("app.services.agentic_service.PlannerAgent.run", lambda self, state: state)
    monkeypatch.setattr("app.services.agentic_service.RetrieverAgent.run", lambda self, state: state)
    monkeypatch.setattr("app.services.agentic_service.GeneratorAgent.run", lambda self, state, attempt=0: generator_run(state, attempt))
    monkeypatch.setattr(
        "app.agents.formatter_agent._build_excel",
        lambda cases: str(tmp_path / "result.xlsx"),
    )

    state = generate_test_cases_agentic(
        outline.id,
        db_session,
        max_review_rounds=0,
        enable_planner=False,
        enable_reviewer=False,
    )

    run = db_session.query(TestCaseGenerationRun).filter_by(id=state.run_id).one()
    db_session.refresh(outline)
    assert db_session.query(TestCase).filter_by(outline_id=outline.id).count() == 2
    assert outline.total_scenes == 2
    assert outline.processed_scenes == 2
    assert outline.generated_count == 2
    assert run.total_scenes == 2
    assert run.processed_scenes == 2
    assert run.generated_count == 2


def test_agentic_service_persists_parser_scenes_for_review(db_session, monkeypatch):
    outline = TestCaseOutline(
        title="审批测试点",
        supplement="登录与退出",
        scenes=[],
        status="pending",
    )
    db_session.add(outline)
    db_session.commit()
    db_session.refresh(outline)

    parsed_scenes = [
        {"scene": "用户登录", "requirement": "身份认证"},
        {"scene": "用户退出", "requirement": "身份认证"},
    ]

    def parser_run(state):
        state.status = "parsing"
        state.scenes = parsed_scenes
        return state

    def formatter_run(state):
        state.status = "completed"
        return state

    monkeypatch.setattr("app.services.agentic_service.ParserAgent.run", lambda self, state: parser_run(state))
    monkeypatch.setattr("app.services.agentic_service.RetrieverAgent.run", lambda self, state: state)
    monkeypatch.setattr("app.services.agentic_service.GeneratorAgent.run", lambda self, state, attempt=0: state)
    monkeypatch.setattr("app.services.agentic_service.FormatterAgent.run", lambda self, state: formatter_run(state))

    generate_test_cases_agentic(
        outline.id,
        db_session,
        max_review_rounds=0,
        enable_planner=False,
        enable_reviewer=False,
    )

    db_session.refresh(outline)
    assert outline.scenes == parsed_scenes
