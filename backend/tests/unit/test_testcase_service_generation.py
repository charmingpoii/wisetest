from unittest.mock import MagicMock

import pytest

from app.services import testcase_service


def test_outline_accepts_structured_dict_without_second_model_call(monkeypatch, mock_rag_service):
    structured = MagicMock()
    structured.invoke.return_value = {"scenes": [{"scene": "退出登录后拒绝旧会话"}]}
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured))
    raw_invoke = MagicMock()
    monkeypatch.setattr(mock_rag_service.llm_gen, "invoke", raw_invoke)

    scenes = testcase_service._extract_scenes_from_text("退出登录后旧会话必须失效", functional_outline=True)

    assert scenes[0]["scene"] == "退出登录后拒绝旧会话"
    raw_invoke.assert_not_called()


def test_generation_retries_empty_result(monkeypatch):
    generated_case = {"title": "recovered case"}
    generate = MagicMock(side_effect=[[], [generated_case]])
    monkeypatch.setattr(testcase_service, "generate_test_case", generate)
    monkeypatch.setattr(testcase_service.time, "sleep", lambda _: None)

    result = testcase_service._generate_test_case_with_retry(
        "scene A",
        max_retries=2,
    )

    assert result == [generated_case]
    assert generate.call_count == 2


def test_generation_accepts_structured_dict_response(monkeypatch, mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke.return_value = {
        "cases": [
            {
                "title": "structured case",
                "steps": [{"step_no": 1, "action": "perform action"}],
                "expected_result": "observable result",
                "scene_index": 0,
            }
        ]
    }
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured_llm))
    raw_invoke = MagicMock()
    monkeypatch.setattr(mock_rag_service.llm_gen, "invoke", raw_invoke)
    monkeypatch.setattr(testcase_service, "_record_generate_usage", lambda *args, **kwargs: None)

    result = testcase_service.generate_test_case("scene A")

    assert [case["title"] for case in result] == ["structured case"]
    raw_invoke.assert_not_called()


def test_generation_records_empty_structured_call_before_raw_fallback(monkeypatch, mock_rag_service):
    raw_structured_response = MagicMock()
    structured_llm = MagicMock()
    structured_llm.invoke.return_value = {
        "parsed": {"cases": []},
        "raw": raw_structured_response,
    }
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured_llm))
    raw_response = MagicMock()
    raw_response.content = (
        '[{"title": "raw case", "steps": [{"step_no": 1, "action": "perform"}], '
        '"expected_result": "observable", "scene_index": 0}]'
    )
    monkeypatch.setattr(mock_rag_service.llm_gen, "invoke", MagicMock(return_value=raw_response))
    recorded = []
    monkeypatch.setattr(
        testcase_service,
        "_record_generate_usage",
        lambda *args, **kwargs: recorded.append((args, kwargs)),
    )

    result = testcase_service.generate_test_case("scene A")

    assert [case["title"] for case in result] == ["raw case"]
    assert [args[2] for args, _ in recorded] == [raw_structured_response, raw_response]
    assert [kwargs["request_type"] for _, kwargs in recorded] == [
        "generator.structured_json",
        "generator.raw_json",
    ]


def test_global_dedup_keeps_one_case_for_each_scene():
    duplicate_content = {
        "title": "same validation",
        "expected_result": "same result",
    }

    result = testcase_service._deduplicate_cases_global(
        [
            {**duplicate_content, "scene_index": 0},
            {**duplicate_content, "scene_index": 1},
        ]
    )

    assert [case["scene_index"] for case in result] == [0, 1]


@pytest.mark.parametrize("deduplicate", [
    testcase_service._deduplicate_cases,
    testcase_service._deduplicate_cases_global,
])
def test_dedup_preserves_distinct_inputs_and_outcomes(deduplicate):
    cases = [
        {"scene_index": 0, "title": "验证字段在闭区间边界的输入校验", "test_data": "1", "expected_result": "接受"},
        {"scene_index": 0, "title": "验证字段在闭区间边界的输入校验", "test_data": "10", "expected_result": "接受"},
        {"scene_index": 0, "title": "验证字段在闭区间边界的输入校验", "test_data": "0", "expected_result": "拒绝"},
        {"scene_index": 0, "title": "验证字段在闭区间边界的输入校验", "test_data": "11", "expected_result": "拒绝"},
    ]
    other_outcome = {**cases[0], "expected_result": "暂存输入，等待人工审核"}
    assert deduplicate(cases + [other_outcome, {**cases[0], "test_data": " 1 "}]) == cases + [other_outcome]
