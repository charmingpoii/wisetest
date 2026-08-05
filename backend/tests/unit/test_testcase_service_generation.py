from unittest.mock import MagicMock

from app.services import testcase_service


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
    mock_rag_service.get_structured_llm.return_value = structured_llm
    mock_rag_service.llm_gen.invoke.reset_mock()
    monkeypatch.setattr(testcase_service, "_record_generate_usage", lambda *args, **kwargs: None)

    result = testcase_service.generate_test_case("scene A")

    assert [case["title"] for case in result] == ["structured case"]
    mock_rag_service.llm_gen.invoke.assert_not_called()


def test_generation_records_empty_structured_call_before_raw_fallback(monkeypatch, mock_rag_service):
    raw_structured_response = MagicMock()
    structured_llm = MagicMock()
    structured_llm.invoke.return_value = {
        "parsed": {"cases": []},
        "raw": raw_structured_response,
    }
    mock_rag_service.get_structured_llm.return_value = structured_llm
    raw_response = MagicMock()
    raw_response.content = (
        '[{"title": "raw case", "steps": [{"step_no": 1, "action": "perform"}], '
        '"expected_result": "observable", "scene_index": 0}]'
    )
    mock_rag_service.llm_gen.invoke.return_value = raw_response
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
