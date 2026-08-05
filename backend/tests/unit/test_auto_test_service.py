import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.schemas.auto_test import TestPlanBatch
from app.services.api_spec_parser import parse_api_document
from app.services.auto_test_service import (
    OperationScopeError,
    _ai_prompt,
    _base_scenario,
    _build_files,
    _deduplicate_scenarios,
    _error_category,
    _file_manifest,
    _generate_ai_scenarios,
    _path_identifier,
    _requires_ai_scenarios,
    _test_function_name,
    _test_source,
    _validate_ai_batch,
    validate_generated_files,
)


def _operation():
    return {
        "operation_key": "post_orders",
        "group": "Orders",
        "name": "Create order",
        "method": "POST",
        "path": "/orders/{orderId}",
        "parameters": [
            {"name": "orderId", "in": "path", "required": True, "schema": {"type": "integer"}},
            {"name": "dryRun", "in": "query", "schema": {"type": "boolean", "default": False}},
        ],
        "request_body": {
            "content": {
                "application/json": {
                    "schema": {"type": "object", "properties": {"sku": {"type": "string"}}}
                }
            }
        },
        "responses": {"201": {"description": "created"}},
        "examples": [],
        "variables": ["orderId"],
        "auth": [],
    }


def test_base_scenario_uses_documented_inputs_and_status():
    scenario = _base_scenario(_operation())
    assert scenario["inputs"]["path"]["orderId"] == 1
    assert scenario["inputs"]["query"]["dryRun"] is False
    assert scenario["inputs"]["json"]["sku"] == "example"
    assert scenario["expected_status"] == 201
    assert scenario["assertions"]


def test_manifest_ids_are_stable_and_paths_are_guarded():
    files = {"README.md": "# API\n", "tests/test_orders.py": "def test_ok():\n    assert True\n"}
    first = _file_manifest(files)
    second = _file_manifest(files)
    assert first == second
    assert len({item["id"] for item in first}) == 2

    invalid = validate_generated_files({"../escape.py": "def test_bad():\n    assert True\n"}, [], [])
    assert invalid["status"] == "failed"
    assert invalid["issues"][0]["code"] == "unsafe_path"


def _version():
    return SimpleNamespace(
        rule_snapshot={"content": "覆盖正常和异常输入"},
        skill_snapshots=[],
        supplement=None,
        client_type="httpx",
        auth_config={"type": "none"},
    )


def _valid_plan(operation_key="post_orders", name="invalid token", status=401):
    return {
        "scenarios": [
            {
                "name": name,
                "operation_key": operation_key,
                "inputs": {"headers": {"Authorization": "Bearer invalid"}},
                "expected_status": status,
                "assertions": ["status is rejected"],
            }
        ]
    }


def test_readable_function_name_uses_operation_id_scenario_and_status():
    operation = {**_operation(), "operation_id": "uploadFile", "path": "/files"}
    scenario = {**_base_scenario(operation), "expected_status": 201}
    name = _test_function_name(operation, scenario, 1, set())
    assert name == "test_post_upload_file__basic_success__201"


def test_path_fallback_chinese_scenario_docstring_long_names_and_collision():
    operation = {**_operation(), "operation_id": None, "name": "上传附件", "path": "/users/{userId}"}
    scenario = {
        "name": "文件过大",
        "operation_key": operation["operation_key"],
        "inputs": {},
        "expected_status": 413,
        "assertions": ["响应拒绝请求"],
        "source": "ai",
    }
    source = _test_source("Users", [(operation, scenario, 2)], set())
    tree = ast.parse(source)
    test_node = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
    assert test_node.name == "test_post_users_by_user_id__scenario_02__413"
    assert ast.get_docstring(test_node) == "POST /users/{userId} | 上传附件 | 文件过大 | operation_key=post_orders"
    assert _path_identifier("/users/{userId}") == "users_by_user_id"

    long_operation = {**operation, "operation_id": "get" + "VeryLongResource" * 20}
    used = set()
    first = _test_function_name(long_operation, scenario, 2, used)
    second = _test_function_name(long_operation, scenario, 2, used)
    assert len(first) <= 180
    assert len(second) <= 180
    assert first.endswith("__scenario_02__413")
    assert first != second
    assert len(second.rsplit("_", 1)[-1]) == 6


def test_ai_prompt_contains_schema_example_and_compact_operation_projection():
    operation = _operation()
    operation["parameters"][0]["schema"] = {
        "type": "object",
        "properties": {"nested": {"type": "object", "properties": {"leaf": {"type": "string"}}}},
        "internal_only": "x" * 5000,
    }
    messages = _ai_prompt(_version(), [operation])
    payload = json.loads(messages[1][1])
    assert payload["target_json_schema"]["required"] == ["scenarios"]
    assert payload["valid_example"]["scenarios"][0]["name"]
    assert payload["existing_base_scenarios"][0]["source"] == "deterministic"
    assert payload["operations"][0]["method"] == "POST"
    assert "internal_only" not in json.dumps(payload["operations"], ensure_ascii=False)


def test_simple_documented_success_skips_ai_but_risk_dimensions_do_not(monkeypatch, mock_rag_service):
    simple = {
        "operation_key": "get_health",
        "operation_id": "getHealth",
        "group": "System",
        "name": "Health",
        "method": "GET",
        "path": "/health",
        "parameters": [],
        "request_body": None,
        "responses": {"200": {"description": "ok"}},
        "examples": [],
        "auth": [],
    }
    assert _requires_ai_scenarios(_version(), simple) is False
    assert _requires_ai_scenarios(_version(), {**simple, "responses": {"200": {}, "503": {}}}) is True
    assert _requires_ai_scenarios(_version(), {**simple, "parameters": [{"name": "verbose"}]}) is True
    assert _requires_ai_scenarios(SimpleNamespace(supplement="覆盖超时场景"), simple) is True
    assert _requires_ai_scenarios(SimpleNamespace(supplement=None, skill_snapshots=[{"content": "鉴权检查"}]), simple) is True

    structured_factory = MagicMock()
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", structured_factory)
    scenarios, warnings, diagnostics = _generate_ai_scenarios(MagicMock(), _version(), [simple])
    assert scenarios == warnings == diagnostics == []
    structured_factory.assert_not_called()


def test_scenario_deduplication_uses_executable_inputs_and_status():
    base = {
        "name": "基础成功场景",
        "operation_key": "get_health",
        "inputs": {"path": {}, "query": {}, "headers": {"X-Trace": "same"}},
        "expected_status": 200,
        "assertions": ["status documented"],
        "source": "deterministic",
    }
    duplicate = {
        "name": "normal response",
        "operation_key": "get_health",
        "inputs": {"headers": {"x-trace": "same"}},
        "expected_status": 200,
        "assertions": ["different text that is not rendered"],
        "source": "ai",
    }
    distinct = {**duplicate, "name": "unavailable", "expected_status": 503}

    scenarios, removed = _deduplicate_scenarios([base, duplicate, distinct])

    assert scenarios == [base, distinct]
    assert removed == 1


def test_validate_ai_batch_rejects_missing_fields_object_assertions_scope_and_empty():
    with pytest.raises(ValidationError):
        _validate_ai_batch(
            {"scenarios": [{"operation_key": "post_orders", "assertions": {"status": 201}}]},
            {"post_orders"},
        )
    with pytest.raises(OperationScopeError, match="批次外"):
        _validate_ai_batch(_valid_plan("other"), {"post_orders"})
    with pytest.raises(OperationScopeError, match="未覆盖"):
        _validate_ai_batch(_valid_plan("post_orders"), {"post_orders", "get_users"})
    with pytest.raises(ValidationError):
        _validate_ai_batch({"scenarios": []}, {"post_orders"})
    assert _error_category(RuntimeError("LLM unavailable")) == "transport_error"


def test_ai_generation_strict_success_records_one_attempt(monkeypatch, mock_rag_service):
    structured = MagicMock()
    structured.invoke.return_value = TestPlanBatch.model_validate(_valid_plan())
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured))
    usage = MagicMock()
    monkeypatch.setattr("app.services.auto_test_service.record_llm_usage", usage)

    scenarios, warnings, diagnostics = _generate_ai_scenarios(MagicMock(), _version(), [_operation()])

    assert scenarios[0]["source"] == "ai"
    assert warnings == []
    assert diagnostics[0]["success_mode"] == "structured_json"
    assert len(diagnostics[0]["attempts"]) == 1
    assert usage.call_count == 1


@pytest.mark.parametrize(
    "strict_result",
    [TimeoutError("Request timed out"), {"scenarios": [{"operation_key": "post_orders"}]}],
)
def test_ai_generation_repairs_timeout_or_schema_failure(monkeypatch, mock_rag_service, strict_result):
    structured = MagicMock()
    if isinstance(strict_result, Exception):
        structured.invoke.side_effect = strict_result
    else:
        structured.invoke.return_value = strict_result
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured))
    mock_rag_service.llm_gen.invoke = MagicMock(return_value=SimpleNamespace(content=json.dumps(_valid_plan())))
    usage = MagicMock()
    monkeypatch.setattr("app.services.auto_test_service.record_llm_usage", usage)

    scenarios, warnings, diagnostics = _generate_ai_scenarios(MagicMock(), _version(), [_operation()])

    assert len(scenarios) == 1
    assert warnings == []
    assert diagnostics[0]["success_mode"] == "raw_json_repair"
    assert [attempt["mode"] for attempt in diagnostics[0]["attempts"]] == [
        "structured_json",
        "raw_json_repair",
    ]
    assert usage.call_count == 2
    repair_prompt = mock_rag_service.llm_gen.invoke.call_args.args[0]
    assert "previous_error" in json.loads(repair_prompt[1][1])


def test_ai_generation_double_failure_has_concise_reason_and_no_raw_response(monkeypatch, mock_rag_service):
    structured = MagicMock()
    structured.invoke.side_effect = TimeoutError("Request timed out with secret raw body")
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured))
    invalid = {
        "scenarios": [
            {"operation_key": "post_orders", "assertions": {"status": 201}}
            for _ in range(30)
        ]
    }
    mock_rag_service.llm_gen.invoke = MagicMock(return_value=SimpleNamespace(content=json.dumps(invalid)))
    monkeypatch.setattr("app.services.auto_test_service.record_llm_usage", MagicMock())

    scenarios, warnings, diagnostics = _generate_ai_scenarios(MagicMock(), _version(), [_operation()])

    assert scenarios == []
    assert warnings[0]["code"] == "ai_batch_fallback"
    assert "模型请求超时" in warnings[0]["message"]
    assert "共 " in warnings[0]["message"]
    assert "secret raw body" not in json.dumps({"warnings": warnings, "diagnostics": diagnostics}, ensure_ascii=False)
    assert diagnostics[0]["attempts"][1]["error_category"] == "schema_validation_error"


def test_build_files_keeps_deterministic_case_when_ai_falls_back():
    operation = {**_operation(), "operation_id": "createOrder"}
    project = SimpleNamespace(name="Orders")
    files = _build_files(project, _version(), [operation], [_base_scenario(operation)])
    test_content = files["tests/test_orders.py"]
    assert "def test_post_create_order__basic_success__201" in test_content
    validation = validate_generated_files(files, [operation["operation_key"]], [_base_scenario(operation)])
    assert validation["status"] == "passed"


def test_demo_openapi_generates_two_valid_batches_and_unique_python_names(monkeypatch, mock_rag_service):
    source = Path(__file__).parents[3] / "otherfile" / "api-automation-demo-openapi.yaml"
    parsed = parse_api_document(str(source))
    operations = parsed["operations"]
    monkeypatch.setattr("app.services.auto_test_service.settings.AUTO_TEST_AI_BATCH_SIZE", 10)

    structured = MagicMock()

    def invoke(messages):
        payload = json.loads(messages[1][1])
        return {
            "scenarios": [
                {
                    "name": "documented response",
                    "operation_key": operation["operation_key"],
                    "inputs": {},
                    "expected_status": 200,
                    "assertions": ["response is documented"],
                }
                for operation in payload["operations"]
            ]
        }

    structured.invoke.side_effect = invoke
    monkeypatch.setattr(mock_rag_service, "get_structured_llm", MagicMock(return_value=structured))
    monkeypatch.setattr("app.services.auto_test_service.record_llm_usage", MagicMock())

    ai_scenarios, warnings, diagnostics = _generate_ai_scenarios(MagicMock(), _version(), operations)
    scenarios = [*[_base_scenario(operation) for operation in operations], *ai_scenarios]
    files = _build_files(SimpleNamespace(name=parsed["title"]), _version(), operations, scenarios)
    validation = validate_generated_files(files, [operation["operation_key"] for operation in operations], scenarios)

    assert len(diagnostics) == 2
    assert warnings == []
    assert all(item["success_mode"] == "structured_json" for item in diagnostics)
    assert validation["status"] == "passed"
    assert validation["summary"]["covered_operations"] == 13
    python_sources = "\n".join(content for path, content in files.items() if path.startswith("tests/test_"))
    assert "def test_post_upload_file__basic_success__201" in python_sources
