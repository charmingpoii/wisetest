from unittest.mock import MagicMock

from app.agents.reviewer_agent import ReviewerAgent
from app.agents.state import ReviewIssue, ReviewReport, ReviewReportOutput, TestCaseGenerationState


def _make_reviewer_response(reports):
    response = MagicMock()
    response.reports = reports
    return response


def test_reviewer_detects_duplicates(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "重复用例", "expected_result": "系统提示登录成功", "steps": [{"step_no": 1, "action": "输入用户名"}]},
        {"title": "重复用例", "expected_result": "系统提示登录成功", "steps": [{"step_no": 1, "action": "输入用户名"}]},
    ]
    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is False
    assert any(i.type == "duplicate" for i in state.reviews[0].issues)


def test_reviewer_detects_empty_steps(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "空步骤用例", "expected_result": "系统提示登录成功", "steps": []},
    ]
    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is False
    assert any(i.type == "empty_steps" for i in state.reviews[0].issues)


def test_reviewer_detects_vague_expected(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "模糊预期", "expected_result": "正常", "steps": [{"step_no": 1, "action": "输入用户名"}]},
    ]
    state = ReviewerAgent().run(state)

    assert any(i.type == "vague_expected" for i in state.reviews[0].issues)


def test_reviewer_passes_clean_cases(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "正确密码登录", "expected_result": "系统跳转至首页", "steps": [{"step_no": 1, "action": "输入正确密码"}]},
    ]
    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is True


def test_reviewer_llm_merge(mock_rag_service):
    llm_report = ReviewReport(
        scene_index=0,
        passed=False,
        issues=[ReviewIssue(type="hallucination", severity="high", description="用例与场景无关", suggestion="删除该用例")],
        suggestions="删除无关用例",
    )
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value=_make_reviewer_response([llm_report]))
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "正确密码登录", "expected_result": "系统跳转至首页", "steps": [{"step_no": 1, "action": "输入正确密码"}]},
    ]
    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is False
    assert any(i.type == "hallucination" for i in state.reviews[0].issues)
