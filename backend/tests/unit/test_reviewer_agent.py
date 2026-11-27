from unittest.mock import MagicMock

from app.agents.reviewer_agent import ReviewerAgent
from app.agents.state import CoverageCheck, PlanConstraint, RequirementCheck, ReviewIssue, ReviewReport, ReviewReportOutput, ScenePlan, TestCaseGenerationState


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


def test_reviewer_rejects_scene_without_cases(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "scene without generated cases"}],
        cases={0: []},
    )

    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is False
    assert any(i.type == "missing_key_point" for i in state.reviews[0].issues)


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


def test_reviewer_requires_deep_review_for_clean_cases(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("skip LLM"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "用户登录"}],
    )
    state.cases[0] = [
        {"title": "正确密码登录", "expected_result": "系统跳转至首页", "steps": [{"step_no": 1, "action": "输入正确密码"}]},
    ]
    state = ReviewerAgent().run(state)

    assert state.reviews[0].passed is False
    assert any(issue.type == "review_unavailable" for issue in state.reviews[0].issues)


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


def test_reviewer_records_raw_usage_when_llm_returns_no_reports(monkeypatch, mock_rag_service):
    raw_response = MagicMock()
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value={"parsed": {"reports": []}, "raw": raw_response})
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)
    recorded = []
    monkeypatch.setattr(
        "app.agents.reviewer_agent.record_outline_llm_usage",
        lambda *args, **kwargs: recorded.append((args, kwargs)),
    )
    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    state.cases[0] = [
        {"title": "case", "expected_result": "specific result", "steps": [{"action": "do"}]}
    ]

    ReviewerAgent().run(state)

    assert len(recorded) == 1
    assert recorded[0][0][3] is raw_response


def _constrained_state(target_count=1):
    state = TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    state.plan[0] = ScenePlan(
        scene_index=0,
        base_count=1,
        target_count=target_count,
        max_count=3,
        constraints=[PlanConstraint(
            item_type="coverage",
            item_id="functional",
            required=True,
            priority=10000,
            source_type="rule",
        )],
    )
    state.cases[0] = [
        {"title": "case", "expected_result": "specific result", "steps": [{"action": "do"}]}
    ]
    return state


def test_reviewer_rejects_invalid_constraint_id_and_evidence_index(mock_rag_service):
    llm_report = ReviewReport(
        scene_index=0,
        passed=True,
        coverage_checks=[
            CoverageCheck(item_type="coverage", item_id="invented", covered=True, evidence_case_indices=[0]),
            CoverageCheck(item_type="coverage", item_id="functional", covered=True, evidence_case_indices=[99]),
        ],
    )
    structured_llm = MagicMock()
    structured_llm.invoke.return_value = _make_reviewer_response([llm_report])
    mock_rag_service.get_structured_llm.return_value = structured_llm

    result = ReviewerAgent().run(_constrained_state())

    assert result.reviews[0].passed is False
    assert result.reviews[0].missing_required_items == ["coverage:functional"]
    assert result.reviews[0].coverage_checks[0].evidence_case_indices == []


def test_reviewer_requires_target_count_and_accepts_valid_evidence(mock_rag_service):
    llm_report = ReviewReport(
        scene_index=0,
        passed=True,
        coverage_checks=[
            CoverageCheck(item_type="coverage", item_id="functional", covered=True, evidence_case_indices=[0]),
        ],
    )
    structured_llm = MagicMock()
    structured_llm.invoke.return_value = _make_reviewer_response([llm_report])
    mock_rag_service.get_structured_llm.return_value = structured_llm

    result = ReviewerAgent().run(_constrained_state(target_count=2))

    assert result.reviews[0].passed is False
    assert result.reviews[0].missing_required_items == []
    assert result.reviews[0].additional_count == 1


def test_reviewer_does_not_enforce_adaptive_target_count(mock_rag_service):
    state = _constrained_state(target_count=2)
    state.plan[0].count_enforced = False
    report = ReviewReport(
        scene_index=0,
        passed=True,
        coverage_checks=[CoverageCheck(
            item_type="coverage", item_id="functional", covered=True, evidence_case_indices=[0],
        )],
    )

    result = ReviewerAgent()._merge_reports([ReviewReport(scene_index=0, passed=True)], [report], state)
    prompt = ReviewerAgent()._build_review_prompt(state, [ReviewReport(scene_index=0, passed=True)])

    assert result[0].passed is True
    assert result[0].additional_count == 0
    assert not any(issue.type == "count_mismatch" for issue in result[0].issues)
    assert "无固定数量，以需求覆盖与质量为准" in prompt


def test_reviewer_missing_llm_result_means_missing_required_evidence(monkeypatch, mock_rag_service):
    monkeypatch.setattr(
        mock_rag_service,
        "get_structured_llm",
        MagicMock(side_effect=RuntimeError("unavailable")),
    )

    result = ReviewerAgent().run(_constrained_state())

    assert result.reviews[0].passed is False
    assert result.reviews[0].missing_required_items == ["coverage:functional"]


def test_review_request_failure_is_isolated_to_its_scene(mock_rag_service):
    model = MagicMock()
    model.invoke.side_effect = [RuntimeError('upstream timeout'), ReviewReportOutput(reports=[ReviewReport(scene_index=1, passed=True)])]
    mock_rag_service.get_structured_llm.return_value = model
    state = TestCaseGenerationState(outline_id=1, scenes=[{'scene': 'A'}, {'scene': 'B'}], cases={
        i: [{'title': str(i), 'expected_result': 'specific', 'steps': [{'action': 'do'}]}] for i in range(2)
    })
    ReviewerAgent().run(state)
    assert not state.reviews[0].passed
    assert state.reviews[1].passed
    assert model.invoke.call_count == 2
    assert '场景 1' not in model.invoke.call_args_list[0].args[0][-1].content


def test_source_requirements_need_valid_case_evidence():
    state = _constrained_state()
    state.plan.clear()
    state.requirements = [{'id': 'R1', 'kind': 'requirement', 'scene_indices': [0]}]
    report = ReviewReport(scene_index=0, passed=True, requirement_checks=[
        RequirementCheck(requirement_id='invented', covered=True, evidence_case_indices=[0]),
        RequirementCheck(requirement_id='R1', covered=True, evidence_case_indices=[99]),
    ])
    result = ReviewerAgent()._merge_reports([ReviewReport(scene_index=0, passed=True)], [report], state)[0]
    assert not result.passed
    assert result.missing_required_items == ['requirement:R1']
    assert result.requirement_checks[0].evidence_case_indices == []


def test_full_fixed_budget_repair_preserves_unique_verified_evidence():
    state = _constrained_state(target_count=3)
    state.plan[0].max_count = 3
    state.cases[0] *= 3
    state.requirements = [{"id": "R1", "kind": "requirement", "scene_indices": [0]}]
    state.plan[0].constraints.append(PlanConstraint(
        item_type="coverage", item_id="boundary", required=True, priority=9000, source_type="rule",
    ))
    report = ReviewReport(scene_index=0, passed=False, coverage_checks=[CoverageCheck(
        item_type="coverage", item_id="functional", covered=True, evidence_case_indices=[0, 1, 2],
    )], requirement_checks=[RequirementCheck(requirement_id="R1", covered=True, evidence_case_indices=[2])])

    merged = ReviewerAgent()._merge_reports([ReviewReport(scene_index=0, passed=True)], [report], state)[0]

    assert merged.replace_case_indices == [1]
    assert merged.additional_count == 1
    assert not merged.passed


def test_repair_does_not_remove_only_verified_evidence():
    state = _constrained_state(target_count=1)
    state.plan[0].max_count = 1
    state.plan[0].constraints.append(PlanConstraint(
        item_type="coverage", item_id="boundary", required=True, priority=9000, source_type="rule",
    ))
    report = ReviewReport(scene_index=0, passed=False, coverage_checks=[CoverageCheck(
        item_type="coverage", item_id="functional", covered=True, evidence_case_indices=[0],
    )])
    result = ReviewerAgent()._merge_reports([ReviewReport(scene_index=0, passed=True)], [report], state)[0]
    assert result.replace_case_indices == []
    assert result.additional_count == 0
    assert not result.passed
