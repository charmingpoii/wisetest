from unittest.mock import MagicMock, patch

from app.agents.state import ReviewReport, TestCaseGenerationState
from app.db.models import TestCaseOutline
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
