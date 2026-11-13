import ast
import hashlib
import json
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.files import resolve_managed_file
from app.core.logging import LOGGER as logger
from app.core.time import utc_now
from app.db.models import AutoTestExecution, AutoTestGenerationVersion, AutoTestProject, AutoTestSchedule, AutomationMemory, UITestEnvironmentProfile
from app.schemas.auto_test import TestPlanBatch
from app.schemas.auto_test import AIChangeProposal, AIChangeProposalOut
from app.services.llm_usage_service import record_llm_usage


PYTHON_IMPORT_ALLOWLIST = {"pytest", "httpx", "requests", "src"} | set(sys.stdlib_module_names)
DANGEROUS_CALLS = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "os.system",
    "os.popen",
    "subprocess.run",
    "subprocess.call",
    "subprocess.Popen",
    "shutil.rmtree",
}


def _slug(value: str, fallback: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return (normalized[:48] or fallback).strip("_")


def _snake_identifier(value: str, fallback: str = "") -> str:
    value = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", str(value))
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value)
    normalized = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").lower()
    return normalized or fallback


def _path_identifier(path: str) -> str:
    parts: list[str] = []
    for raw_part in str(path).split("?", 1)[0].strip("/").split("/"):
        if not raw_part:
            continue
        match = re.fullmatch(r"\{([^{}]+)\}", raw_part)
        if match:
            parameter = _snake_identifier(match.group(1), "parameter")
            parts.extend(("by", parameter))
        else:
            slug = _snake_identifier(raw_part)
            if slug:
                parts.append(slug)
    return "_".join(parts) or "root"


def _operation_identifier(operation: dict[str, Any]) -> str:
    operation_id = operation.get("operation_id")
    if operation_id:
        identifier = _snake_identifier(operation_id)
        if identifier:
            return identifier
    return _path_identifier(operation.get("path", ""))


def _test_function_name(
    operation: dict[str, Any],
    scenario: dict[str, Any],
    index: int,
    used_names: set[str],
) -> str:
    method = _snake_identifier(operation.get("method", ""), "request")
    operation_name = _operation_identifier(operation)
    if scenario.get("source") == "deterministic":
        scenario_name = "basic_success"
    else:
        raw_name = str(scenario.get("name") or "")
        scenario_name = _snake_identifier(raw_name) if raw_name.isascii() else ""
        scenario_name = scenario_name or f"scenario_{index:02d}"
    status = int(scenario["expected_status"])
    prefix = f"test_{method}_"
    semantic_suffix = f"__{scenario_name}__{status}"

    def assemble(collision_suffix: str = "") -> str:
        operation_limit = max(1, 180 - len(prefix) - len(semantic_suffix) - len(collision_suffix))
        return f"{prefix}{operation_name[:operation_limit].rstrip('_')}{semantic_suffix}{collision_suffix}"

    base = assemble()
    if base not in used_names:
        used_names.add(base)
        return base

    digest_source = json.dumps(
        {
            "operation_key": operation.get("operation_key"),
            "scenario": scenario.get("name"),
            "index": index,
            "status": status,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(digest_source.encode("utf-8")).hexdigest()[:6]
    candidate = assemble(f"_{digest}")
    salt = 2
    while candidate in used_names:
        digest = hashlib.sha256(f"{digest_source}:{salt}".encode("utf-8")).hexdigest()[:6]
        candidate = assemble(f"_{digest}")
        salt += 1
    used_names.add(candidate)
    return candidate


def _json_literal(value: Any) -> str:
    return repr(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _schema_example(schema: dict[str, Any] | None) -> Any:
    if not isinstance(schema, dict):
        return None
    for key in ("example", "default", "const"):
        if key in schema:
            return schema[key]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    if "oneOf" in schema and schema["oneOf"]:
        return _schema_example(schema["oneOf"][0])
    if "anyOf" in schema and schema["anyOf"]:
        return _schema_example(schema["anyOf"][0])
    if "allOf" in schema:
        result: dict[str, Any] = {}
        for item in schema["allOf"]:
            sample = _schema_example(item)
            if isinstance(sample, dict):
                result.update(sample)
        return result or None
    schema_type = schema.get("type")
    if schema_type == "object" or "properties" in schema:
        return {
            key: sample
            for key, child in schema.get("properties", {}).items()
            if (sample := _schema_example(child)) is not None
        }
    if schema_type == "array":
        sample = _schema_example(schema.get("items"))
        return [] if sample is None else [sample]
    return {"string": "example", "integer": 1, "number": 1.0, "boolean": True}.get(schema_type)


def _base_scenario(operation: dict[str, Any]) -> dict[str, Any]:
    inputs: dict[str, Any] = {"path": {}, "query": {}, "headers": {}}
    for parameter in operation.get("parameters", []):
        if not isinstance(parameter, dict) or not parameter.get("name"):
            continue
        sample = parameter.get("example")
        if sample is None:
            sample = _schema_example(parameter.get("schema"))
        if sample is None and parameter.get("required"):
            sample = "example"
        location = parameter.get("in")
        target = {"path": "path", "query": "query", "header": "headers"}.get(location)
        if target and sample is not None:
            inputs[target][str(parameter["name"])] = sample
    body = operation.get("request_body")
    if isinstance(body, dict):
        content = body.get("content", {})
        if isinstance(content, dict) and content:
            media_type, media = next(iter(content.items()))
            sample = media.get("example") if isinstance(media, dict) else None
            if sample is None and isinstance(media, dict):
                sample = _schema_example(media.get("schema"))
            if sample is not None:
                inputs["json" if "json" in media_type else "data"] = sample
        elif body.get("mode") == "raw" and body.get("raw"):
            try:
                inputs["json"] = json.loads(body["raw"])
            except (TypeError, json.JSONDecodeError):
                inputs["data"] = body["raw"]
    responses = operation.get("responses", {})
    expected = next(
        (int(code) for code in responses if str(code).isdigit() and 200 <= int(code) < 300),
        200,
    )
    return {
        "name": "基础成功场景",
        "operation_key": operation["operation_key"],
        "inputs": inputs,
        "expected_status": expected,
        "assertions": ["响应状态码符合接口文档"],
        "source": "deterministic",
    }


def _requires_ai_scenarios(version: AutoTestGenerationVersion, operation: dict[str, Any]) -> bool:
    if str(version.supplement or "").strip() or (getattr(version, "skill_snapshots", None) or []):
        return True
    if operation.get("parameters") or operation.get("request_body") or operation.get("auth"):
        return True
    if len(operation.get("examples") or []) > 1:
        return True

    responses = operation.get("responses") or {}
    documented_statuses = [str(status).lower() for status in responses]
    if len(documented_statuses) > 1:
        return True
    return any(
        status == "default" or (status.isdigit() and not 200 <= int(status) < 300)
        for status in documented_statuses
    )


def _normalized_scenario_inputs(inputs: Any) -> Any:
    if isinstance(inputs, dict):
        normalized = {}
        for raw_key, value in inputs.items():
            key = str(raw_key)
            if key == "headers" and isinstance(value, dict):
                value = {str(header).lower(): item for header, item in value.items()}
            child = _normalized_scenario_inputs(value)
            if child not in (None, {}, []):
                normalized[key] = child
        return {key: normalized[key] for key in sorted(normalized)}
    if isinstance(inputs, list):
        return [_normalized_scenario_inputs(value) for value in inputs]
    return inputs


def _scenario_execution_signature(scenario: dict[str, Any]) -> str:
    executable = {
        "operation_key": scenario.get("operation_key"),
        "expected_status": int(scenario["expected_status"]),
        "inputs": _normalized_scenario_inputs(scenario.get("inputs") or {}),
    }
    return json.dumps(executable, ensure_ascii=False, sort_keys=True, default=str)


def _deduplicate_scenarios(scenarios: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    removed = 0
    for scenario in scenarios:
        signature = _scenario_execution_signature(scenario)
        if signature in seen:
            removed += 1
            continue
        seen.add(signature)
        unique.append(scenario)
    return unique, removed


def _compact_value(value: Any, depth: int = 0) -> Any:
    if depth >= 3:
        if isinstance(value, dict):
            return {"summary": "object", "keys": list(value)[:20]}
        if isinstance(value, list):
            return {"summary": "array", "items": len(value)}
        return value
    if isinstance(value, dict):
        return {str(key): _compact_value(child, depth + 1) for key, child in list(value.items())[:20]}
    if isinstance(value, list):
        return [_compact_value(child, depth + 1) for child in value[:5]]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "..."
    return value


def _schema_projection(schema: Any, depth: int = 0) -> Any:
    if not isinstance(schema, dict):
        return None
    result = {
        key: _compact_value(schema[key])
        for key in ("type", "format", "description", "enum", "default", "example", "minimum", "maximum", "minLength", "maxLength")
        if key in schema
    }
    if depth < 2 and isinstance(schema.get("properties"), dict):
        result["properties"] = {
            str(key): _schema_projection(child, depth + 1)
            for key, child in list(schema["properties"].items())[:30]
        }
    if depth < 2 and isinstance(schema.get("items"), dict):
        result["items"] = _schema_projection(schema["items"], depth + 1)
    for composition in ("oneOf", "anyOf", "allOf"):
        if depth < 2 and isinstance(schema.get(composition), list):
            result[composition] = [_schema_projection(item, depth + 1) for item in schema[composition][:5]]
    if isinstance(schema.get("required"), list):
        result["required"] = schema["required"][:30]
    return result


def _compact_operation(operation: dict[str, Any]) -> dict[str, Any]:
    parameters = []
    for parameter in operation.get("parameters", []):
        if not isinstance(parameter, dict):
            continue
        parameters.append(
            {
                key: value
                for key, value in {
                    "name": parameter.get("name"),
                    "in": parameter.get("in"),
                    "required": bool(parameter.get("required")),
                    "description": parameter.get("description"),
                    "example": _compact_value(parameter.get("example")),
                    "schema": _schema_projection(parameter.get("schema")),
                }.items()
                if value not in (None, "", [], {})
            }
        )

    request_body = operation.get("request_body")
    body_summary = None
    if isinstance(request_body, dict):
        content = request_body.get("content", {})
        body_summary = {
            "required": bool(request_body.get("required")),
            "content": {
                str(media_type): {
                    key: value
                    for key, value in {
                        "schema": _schema_projection(media.get("schema")) if isinstance(media, dict) else None,
                        "example": _compact_value(media.get("example")) if isinstance(media, dict) else None,
                    }.items()
                    if value not in (None, "", [], {})
                }
                for media_type, media in list(content.items())[:5]
            } if isinstance(content, dict) else {},
        }
        if request_body.get("mode"):
            body_summary["mode"] = request_body.get("mode")
            body_summary["example"] = _compact_value(request_body.get("raw") or request_body.get(request_body.get("mode")))

    responses = operation.get("responses", {})
    response_summary = {
        str(status): {
            "description": response.get("description"),
            "example": _compact_value(response.get("example")),
        } if isinstance(response, dict) else {}
        for status, response in list(responses.items())[:20]
    } if isinstance(responses, dict) else {}
    return {
        "operation_key": operation.get("operation_key"),
        "operation_id": operation.get("operation_id"),
        "name": operation.get("name"),
        "description": operation.get("description"),
        "method": operation.get("method"),
        "path": operation.get("path"),
        "parameters": parameters,
        "request_body": body_summary,
        "response_statuses": response_summary,
        "auth": _compact_value(operation.get("auth", [])),
        "examples": [_compact_value(example) for example in operation.get("examples", [])[:3]],
    }


def _error_summary(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        errors = exc.errors()
        details = []
        for item in errors[:5]:
            location = ".".join(str(part) for part in item.get("loc", [])) or "root"
            details.append(f"{location}: {item.get('msg', '字段无效')}")
        suffix = f"（共 {len(errors)} 项）" if len(errors) > 5 else ""
        return "；".join(details) + suffix
    if isinstance(exc, json.JSONDecodeError):
        return f"JSON 解析失败（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}"
    if isinstance(exc, OperationScopeError):
        return str(exc)
    category = _error_category(exc)
    if category == "timeout":
        return "模型请求超时"
    if category == "transport_error":
        return f"模型调用失败（{type(exc).__name__}）"
    return f"结构化输出不符合目标 Schema（{type(exc).__name__}）"


def _error_category(exc: Exception) -> str:
    if isinstance(exc, OperationScopeError):
        return "operation_scope_error"
    if isinstance(exc, json.JSONDecodeError):
        return "json_parse_error"
    if isinstance(exc, ValidationError):
        return "schema_validation_error"
    combined = f"{type(exc).__name__} {exc}".lower()
    if "timeout" in combined or "timed out" in combined:
        return "timeout"
    if any(
        marker in combined
        for marker in (
            "connection",
            "gateway",
            "transport",
            "httpstatus",
            "apierror",
            "badrequest",
            "not supported",
            "response_format",
        )
    ):
        return "transport_error"
    if any(marker in combined for marker in ("outputparser", "validation", "schema", "parse")):
        return "schema_validation_error"
    return "transport_error"


class OperationScopeError(ValueError):
    pass


def _validate_ai_batch(value: Any, allowed: set[str]) -> list[dict[str, Any]]:
    parsed = value if isinstance(value, TestPlanBatch) else TestPlanBatch.model_validate(value)
    returned = {scenario.operation_key for scenario in parsed.scenarios}
    outside = sorted(returned - allowed)
    missing = sorted(allowed - returned)
    if outside:
        raise OperationScopeError(f"模型返回了批次外 operation_key: {', '.join(outside[:5])}")
    if missing:
        raise OperationScopeError(f"模型未覆盖批次 operation_key: {', '.join(missing[:5])}")
    return [{**scenario.model_dump(), "source": "ai"} for scenario in parsed.scenarios]


def _response_json(response: Any) -> Any:
    content = response if isinstance(response, str) else getattr(response, "content", None)
    if not isinstance(content, str):
        raise json.JSONDecodeError("模型响应不是 JSON 文本", "", 0)
    return json.loads(content)


def _ai_prompt(
    version: AutoTestGenerationVersion,
    operations: list[dict[str, Any]],
    *,
    repair_error: str | None = None,
) -> list[Any]:
    rule_content = (version.rule_snapshot or {}).get("content", "")
    skill_content = "\n\n".join(item.get("content", "") for item in (version.skill_snapshots or []))
    schema = TestPlanBatch.model_json_schema()
    example = {
        "scenarios": [
            {
                "name": "invalid token",
                "operation_key": operations[0]["operation_key"],
                "inputs": {"headers": {"Authorization": "Bearer invalid"}},
                "expected_status": 401,
                "assertions": ["响应状态码为 401", "响应体包含错误信息"],
            }
        ]
    }
    payload = {
        "operations": [_compact_operation(operation) for operation in operations],
        "existing_base_scenarios": [_base_scenario(operation) for operation in operations],
        "rule": rule_content[:12000],
        "skills": skill_content[:12000],
        "supplement": version.supplement or "",
        "target_json_schema": schema,
        "valid_example": example,
    }
    repair_instruction = ""
    if repair_error:
        payload["previous_error"] = repair_error
        repair_instruction = "上一次结构化请求失败。请根据 previous_error 修复输出。"
    return [
        (
            "system",
            (
                "你是接口测试场景规划器。必须返回一个符合 target_json_schema 的 JSON 对象。"
                "根对象必须包含非空 scenarios 数组；每个场景必须包含非空 name、operation_key、"
                "inputs 对象、100-599 的 expected_status，以及至少一个字符串组成的 assertions 数组。"
                "不得输出 Python、Shell、模板代码或凭据。每个场景必须引用输入 operation_key，"
                "existing_base_scenarios 已经包含基础成功用例，不得生成与其 inputs 和 expected_status 相同的场景。"
                "每个输入接口至少生成一个有增量价值的异常、边界或业务场景，"
                "只描述输入数据、预期 HTTP 状态码和可由响应验证的断言。"
                f"{repair_instruction}只返回 JSON 对象，不要输出 Markdown、代码围栏或解释。"
            ),
        ),
        ("human", json.dumps(payload, ensure_ascii=False, default=str)),
    ]


def _generate_ai_scenarios(
    db: Session,
    version: AutoTestGenerationVersion,
    operations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not operations:
        return [], [], []
    from app.services.rag_service import rag_service

    scenarios: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    operations = [operation for operation in operations if _requires_ai_scenarios(version, operation)]
    if not operations:
        return [], [], []
    batch_size = max(1, settings.AUTO_TEST_AI_BATCH_SIZE)
    for batch_index, start in enumerate(range(0, len(operations), batch_size)):
        batch = operations[start : start + batch_size]
        allowed = {operation["operation_key"] for operation in batch}
        batch_diagnostic = {
            "batch": batch_index + 1,
            "operation_keys": sorted(allowed),
            "attempts": [],
            "success_mode": None,
        }

        strict_response = None
        strict_error: Exception | None = None
        started = time.monotonic()
        try:
            structured_llm = rag_service.get_structured_llm(TestPlanBatch)
            strict_response = structured_llm.invoke(_ai_prompt(version, batch))
            valid = _validate_ai_batch(strict_response, allowed)
            scenarios.extend(valid)
            batch_diagnostic["success_mode"] = "structured_json"
        except Exception as exc:
            strict_error = exc
            logger.info(f"Auto-test structured AI batch failed batch={batch_index}: {_error_summary(exc)}")
        strict_latency = int((time.monotonic() - started) * 1000)
        strict_attempt = {
            "mode": "structured_json",
            "latency_ms": strict_latency,
            "result": "failed" if strict_error else "success",
        }
        if strict_error:
            strict_attempt["error_category"] = _error_category(strict_error)
            strict_attempt["error_summary"] = _error_summary(strict_error)
        batch_diagnostic["attempts"].append(strict_attempt)
        record_llm_usage(
            db,
            outline_id=None,
            scene_index=batch_index,
            request_type="auto_test.generate_project.structured_json",
            response=strict_response,
            latency_ms=strict_latency,
            error=strict_error,
        )

        repair_error: Exception | None = None
        if strict_error:
            repair_response = None
            started = time.monotonic()
            try:
                repair_response = rag_service.llm_gen.invoke(
                    _ai_prompt(version, batch, repair_error=_error_summary(strict_error))
                )
                valid = _validate_ai_batch(_response_json(repair_response), allowed)
                scenarios.extend(valid)
                batch_diagnostic["success_mode"] = "raw_json_repair"
            except Exception as exc:
                repair_error = exc
                logger.info(f"Auto-test raw JSON repair failed batch={batch_index}: {_error_summary(exc)}")
            repair_latency = int((time.monotonic() - started) * 1000)
            repair_attempt = {
                "mode": "raw_json_repair",
                "latency_ms": repair_latency,
                "result": "failed" if repair_error else "success",
            }
            if repair_error:
                repair_attempt["error_category"] = _error_category(repair_error)
                repair_attempt["error_summary"] = _error_summary(repair_error)
            batch_diagnostic["attempts"].append(repair_attempt)
            record_llm_usage(
                db,
                outline_id=None,
                scene_index=batch_index,
                request_type="auto_test.generate_project.raw_json_repair",
                response=repair_response,
                latency_ms=repair_latency,
                error=repair_error,
            )

        if strict_error and repair_error:
            strict_reason = _error_summary(strict_error)
            repair_reason = _error_summary(repair_error)
            warnings.append(
                {
                    "code": "ai_batch_fallback",
                    "message": f"第 {batch_index + 1} 批：{strict_reason}；JSON 修复失败：{repair_reason}，已使用基础用例。",
                    "operation_keys": sorted(allowed),
                }
            )
        diagnostics.append(batch_diagnostic)
    return scenarios, warnings, diagnostics


def _env_example(auth: dict[str, Any]) -> str:
    names = ["BASE_URL"]
    mapping = {
        "bearer": [auth.get("token_env")],
        "basic": [auth.get("username_env"), auth.get("password_env")],
        "api_key": [auth.get("api_key_env")],
        "custom_header": [auth.get("header_value_env")],
    }
    names.extend(name for name in mapping.get(auth.get("type"), []) if name)
    return "\n".join(f"{name}=" for name in dict.fromkeys(names)) + "\n"


def _client_source(client_type: str, auth: dict[str, Any]) -> str:
    import_line = "import httpx" if client_type == "httpx" else "import requests"
    session_init = "self._client = httpx.Client(base_url=self.base_url, timeout=30.0)" if client_type == "httpx" else "self._client = requests.Session()"
    request_call = (
        "return self._client.request(method, path, params=params, headers=merged_headers, json=json_body, data=data, auth=self._basic_auth())"
        if client_type == "httpx"
        else "return self._client.request(method, self.base_url + path, params=params, headers=merged_headers, json=json_body, data=data, auth=self._basic_auth(), timeout=30)"
    )
    close_call = "self._client.close()"
    auth_json = _json_literal(auth)
    return f'''import json
import os

{import_line}


AUTH_CONFIG = json.loads({auth_json})


class ApiClient:
    def __init__(self):
        self.base_url = os.getenv("BASE_URL", "").rstrip("/")
        if not self.base_url:
            raise RuntimeError("BASE_URL is required")
        {session_init}

    def _auth_headers(self):
        auth_type = AUTH_CONFIG.get("type", "none")
        if auth_type == "bearer":
            return {{"Authorization": "Bearer " + os.getenv(AUTH_CONFIG["token_env"], "")}}
        if auth_type == "api_key":
            return {{AUTH_CONFIG["header_name"]: os.getenv(AUTH_CONFIG["api_key_env"], "")}}
        if auth_type == "custom_header":
            return {{AUTH_CONFIG["header_name"]: os.getenv(AUTH_CONFIG["header_value_env"], "")}}
        return {{}}

    def _basic_auth(self):
        if AUTH_CONFIG.get("type") != "basic":
            return None
        return (
            os.getenv(AUTH_CONFIG["username_env"], ""),
            os.getenv(AUTH_CONFIG["password_env"], ""),
        )

    def request(self, method, path, inputs=None):
        inputs = inputs or {{}}
        for name, value in inputs.get("path", {{}}).items():
            path = path.replace("{{" + name + "}}", str(value))
        merged_headers = self._auth_headers()
        merged_headers.update(inputs.get("headers", {{}}))
        params = inputs.get("query", {{}})
        json_body = inputs.get("json")
        data = inputs.get("data")
        {request_call}

    def close(self):
        {close_call}
'''


def _test_source(
    group: str,
    entries: list[tuple[dict[str, Any], dict[str, Any], int]],
    used_test_names: set[str],
) -> str:
    lines = ["import json", "", ""]
    for operation, scenario, index in entries:
        function_name = _test_function_name(operation, scenario, index, used_test_names)
        trace = (
            f"{operation['method']} {operation['path']} | {operation.get('name') or ''} | "
            f"{scenario.get('name') or ''} | operation_key={operation['operation_key']}"
        )
        inputs_literal = _json_literal(scenario.get("inputs", {}))
        lines.extend(
            [
                f"def {function_name}(api_client):",
                f"    {json.dumps(trace, ensure_ascii=False)}",
                f"    inputs = json.loads({inputs_literal})",
                f"    response = api_client.request({operation['method']!r}, {operation['path']!r}, inputs)",
                f"    assert response.status_code == {int(scenario['expected_status'])}",
                "    assert response is not None",
                "",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _build_files(
    project: AutoTestProject,
    version: AutoTestGenerationVersion,
    operations: list[dict[str, Any]],
    scenarios: list[dict[str, Any]],
) -> dict[str, str]:
    package = "httpx" if version.client_type == "httpx" else "requests"
    files = {
        "README.md": (
            f"# {project.name}\n\n"
            "该项目由平台从接口文档生成。平台仅执行静态检查，不会运行这些测试。\n\n"
            "## 本地运行\n\n"
            "1. 创建虚拟环境并安装 `requirements.txt`。\n"
            "2. 将 `.env.example` 复制为 `.env`，填写本地或测试环境变量。\n"
            "3. 将 `.env` 中的变量导入当前终端后运行 `pytest`。\n\n"
            "不要提交真实密钥，也不要直接指向生产环境。\n"
        ),
        "requirements.txt": f"pytest>=8.0,<9\n{package}>=0.27,<1\n",
        "pytest.ini": "[pytest]\ntestpaths = tests\npython_files = test_*.py\naddopts = -q\n",
        ".env.example": _env_example(version.auth_config or {}),
        "src/__init__.py": "",
        "src/client.py": _client_source(version.client_type, version.auth_config or {}),
        "tests/__init__.py": "",
        "conftest.py": (
            "import pytest\n\n"
            "from src.client import ApiClient\n\n\n"
            "@pytest.fixture(scope=\"session\")\n"
            "def api_client():\n"
            "    client = ApiClient()\n"
            "    yield client\n"
            "    client.close()\n"
        ),
        "data/operations.json": json.dumps(operations, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        "data/scenarios.json": json.dumps(scenarios, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    }
    operation_by_key = {item["operation_key"]: item for item in operations}
    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any], int]]] = defaultdict(list)
    counters: Counter[str] = Counter()
    for scenario in scenarios:
        operation = operation_by_key.get(scenario.get("operation_key"))
        if not operation:
            continue
        key = operation["operation_key"]
        counters[key] += 1
        grouped[operation["group"]].append((operation, scenario, counters[key]))
    used_names: set[str] = set()
    used_test_names: set[str] = set()
    for group, entries in grouped.items():
        base = _slug(group, "ungrouped")
        name = base
        suffix = 2
        while name in used_names:
            name, suffix = f"{base}_{suffix}", suffix + 1
        used_names.add(name)
        files[f"tests/test_{name}.py"] = _test_source(group, entries, used_test_names)
    return files


def _call_name(node: ast.Call) -> str:
    target = node.func
    parts: list[str] = []
    while isinstance(target, ast.Attribute):
        parts.append(target.attr)
        target = target.value
    if isinstance(target, ast.Name):
        parts.append(target.id)
    return ".".join(reversed(parts))


def validate_generated_files(
    files: dict[str, str],
    selected_operation_keys: list[str],
    scenarios: list[dict[str, Any]],
) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    test_names: dict[str, str] = {}
    local_import_roots = {PurePosixPath(path).parts[0].removesuffix(".py") for path in files if path.endswith(".py")}
    allowed_imports = PYTHON_IMPORT_ALLOWLIST | local_import_roots
    for path, content in files.items():
        pure = PurePosixPath(path)
        if pure.is_absolute() or ".." in pure.parts or "\\" in path:
            issues.append({"severity": "error", "code": "unsafe_path", "file": path, "message": "产物路径不安全"})
            continue
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError as exc:
            issues.append({"severity": "error", "code": "syntax_error", "file": path, "line": exc.lineno, "message": str(exc)})
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
                for root in roots:
                    if root not in allowed_imports:
                        issues.append({"severity": "error", "code": "import_not_allowed", "file": path, "line": node.lineno, "message": root})
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root and root not in allowed_imports:
                    issues.append({"severity": "error", "code": "import_not_allowed", "file": path, "line": node.lineno, "message": root})
            elif isinstance(node, ast.Call) and _call_name(node) in DANGEROUS_CALLS:
                issues.append({"severity": "error", "code": "dangerous_call", "file": path, "line": node.lineno, "message": _call_name(node)})
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                if node.name in test_names:
                    issues.append({"severity": "error", "code": "duplicate_test_name", "file": path, "line": node.lineno, "message": node.name})
                test_names[node.name] = path
                if not any(isinstance(child, ast.Assert) for child in ast.walk(node)):
                    issues.append({"severity": "error", "code": "empty_assertion", "file": path, "line": node.lineno, "message": node.name})

    covered = {item.get("operation_key") for item in scenarios}
    for key in selected_operation_keys:
        if key not in covered:
            issues.append({"severity": "error", "code": "missing_trace", "operation_key": key, "message": "接口未追踪到测试场景"})
    for scenario in scenarios:
        serialized_inputs = json.dumps(scenario.get("inputs", {}), ensure_ascii=False, default=str)
        unresolved = sorted(set(re.findall(r"\{\{([^{}]+)\}\}", serialized_inputs)))
        if unresolved:
            issues.append(
                {
                    "severity": "warning",
                    "code": "unresolved_variable",
                    "operation_key": scenario.get("operation_key"),
                    "message": f"输入仍包含未解析变量: {', '.join(unresolved)}",
                }
            )
    return {
        "status": "failed" if any(item["severity"] == "error" for item in issues) else "passed",
        "issues": issues,
        "summary": {
            "python_files": sum(path.endswith(".py") for path in files),
            "tests": len(test_names),
            "operations": len(selected_operation_keys),
            "covered_operations": len(covered & set(selected_operation_keys)),
        },
    }


def _file_manifest(files: dict[str, str]) -> list[dict[str, Any]]:
    result = []
    for path, content in sorted(files.items()):
        identifier = hashlib.sha256(path.encode("utf-8")).hexdigest()[:20]
        result.append(
            {
                "id": identifier,
                "path": path,
                "size": len(content.encode("utf-8")),
                "language": {".py": "python", ".json": "json", ".md": "markdown", ".ini": "ini"}.get(Path(path).suffix, "text"),
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            }
        )
    return result


def _artifact_directory(project_id: int, version_number: int) -> Path:
    root = Path(settings.UPLOAD_DIR).resolve() / "auto_test_projects" / str(project_id)
    root.mkdir(parents=True, exist_ok=True)
    target = (root / f"v{version_number}").resolve()
    if root not in target.parents:
        raise ValueError("Invalid artifact directory")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    return target


def _write_files(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        target = (root / relative).resolve()
        if root != target and root not in target.parents:
            raise ValueError("Generated file escaped artifact directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")


def source_hash(files: dict[str, str]) -> str:
    payload = [
        {"path": path, "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}
        for path, content in sorted(files.items())
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def materialize_pytest_version(
    db: Session,
    version: AutoTestGenerationVersion,
    files: dict[str, str],
    *,
    origin: str,
    strict_requirements: bool = True,
) -> AutoTestGenerationVersion:
    from app.services.auto_test_storage import validate_pytest_files

    files = validate_pytest_files(files, strict_requirements=strict_requirements)
    validation = validate_generated_files(files, [], [])
    artifact = _artifact_directory(version.project_id, version.version_number)
    _write_files(artifact, files)
    version.generation_manifest = {
        "schema_version": 1,
        "origin": origin,
        "source_hash": source_hash(files),
        "files": _file_manifest(files),
        "warnings": [],
        "selected_operation_keys": [],
        "validation": validation,
    }
    version.validation_results = validation
    version.artifact_path = str(artifact)
    version.test_count = validation["summary"]["tests"]
    version.warning_count = sum(item.get("severity") == "warning" for item in validation["issues"])
    version.status = "completed" if validation["status"] == "passed" else "failed"
    version.error_message = None if version.status == "completed" else "Static validation failed"
    project = db.get(AutoTestProject, version.project_id)
    project.latest_version_id = version.id
    db.commit()
    db.refresh(version)
    return version


def load_version_files(version: AutoTestGenerationVersion) -> dict[str, str]:
    if not version.artifact_path:
        raise ValueError("Script version has no artifact")
    root = resolve_managed_file(version.artifact_path, [settings.UPLOAD_DIR])
    result = {}
    for entry in (version.generation_manifest or {}).get("files", []):
        relative = PurePosixPath(entry.get("path", ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Artifact manifest contains an unsafe path")
        path = (root / relative.as_posix()).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError("Artifact manifest does not match stored files")
        result[relative.as_posix()] = path.read_text(encoding="utf-8")
    return result


def execute_api_test_task(db: Session, execution_id: int):
    from app.core.time import utc_now
    from app.db.models import AutoTestExecution, UITestEnvironmentProfile
    from app.services.auto_test_executor import SandboxError, execute_pytest_project
    from app.services.ui_script_service import decrypt_environment
    from app.services.ui_test_service import _redact_diagnostic

    execution = db.get(AutoTestExecution, execution_id)
    if not execution:
        raise ValueError("API test execution not found")
    version = db.get(AutoTestGenerationVersion, execution.version_id)
    profile = db.get(UITestEnvironmentProfile, execution.environment_profile_id)
    if not version or not version.artifact_path or not profile or profile.archived_at:
        raise ValueError("Pinned execution inputs are unavailable")
    execution.status = "running"
    execution.started_at = utc_now()
    db.commit()
    try:
        root = resolve_managed_file(version.artifact_path, [settings.UPLOAD_DIR])
        variables = {**(profile.variables or {}), **decrypt_environment(profile)}
        code, artifacts, logs, report = execute_pytest_project(
            root,
            variables=variables,
            allowed_hosts=profile.allowed_hosts or [],
            timeout_seconds=execution.timeout_seconds,
        )
        summary = report.get("summary") if isinstance(report, dict) else {}
        summary = summary if isinstance(summary, dict) else {}
        collected = int(summary.get("collected", 0) or 0)
        passed = int(summary.get("passed", 0) or 0)
        failed = int(summary.get("failed", 0) or 0) + int(summary.get("errors", 0) or 0)
        artifact_root = Path(settings.UPLOAD_DIR).resolve() / "auto_test_executions" / str(execution.id)
        artifact_root.mkdir(parents=True, exist_ok=True)
        artifact = artifact_root / "results.tar"
        artifact.write_bytes(artifacts)
        execution.artifact_path = str(artifact)
        execution.aggregate = {"total": collected, "passed": passed, "failed": failed}
        execution.result = {
            "exit_code": code,
            "duration": report.get("duration") if isinstance(report, dict) else None,
            "logs": _redact_diagnostic(logs),
        }
        execution.status = "passed" if code == 0 and collected > 0 and failed == 0 else "failed"
        if collected == 0:
            execution.error_category = "no_tests_collected"
        elif code != 0:
            execution.error_category = "test_failure"
    except (SandboxError, OSError, ValueError) as exc:
        execution.status = "infrastructure_error"
        execution.error_category = "sandbox_or_environment"
        execution.result = {"logs": _redact_diagnostic(str(exc))}
    finally:
        execution.finished_at = utc_now()
        db.commit()
    return execution


def _schedule_interval(value: str) -> int:
    match = re.fullmatch(r"@every\s+(\d+)", value.strip(), re.I)
    if not match:
        raise ValueError("Schedule must use '@every <seconds>'")
    return max(60, int(match.group(1)))


def _validated_schedule_inputs(db: Session, *, project_id: int, version_id: int, environment_profile_id: int):
    project = db.get(AutoTestProject, project_id)
    version = db.get(AutoTestGenerationVersion, version_id)
    profile = db.get(UITestEnvironmentProfile, environment_profile_id)
    if not project:
        raise ValueError("API test project not found")
    if not version or version.project_id != project.id:
        raise ValueError("API test version does not belong to the project")
    if version.status not in {"completed", "generated_with_warnings"} or not version.artifact_path:
        raise ValueError("Only a validated API test version can be scheduled")
    if not profile or profile.archived_at:
        raise ValueError("API test schedule requires an active environment")
    return project, version, profile


def create_auto_test_schedule(db: Session, *, payload, user_id: int) -> AutoTestSchedule:
    _validated_schedule_inputs(
        db,
        project_id=payload.project_id,
        version_id=payload.version_id,
        environment_profile_id=payload.environment_profile_id,
    )
    interval = _schedule_interval(payload.schedule)
    item = AutoTestSchedule(
        project_id=payload.project_id,
        version_id=payload.version_id,
        environment_profile_id=payload.environment_profile_id,
        name=payload.name.strip(),
        schedule=payload.schedule.strip(),
        interval_seconds=interval,
        timezone=payload.timezone.strip(),
        timeout_seconds=payload.timeout_seconds,
        enabled=payload.enabled,
        next_run_at=utc_now() + timedelta(seconds=interval) if payload.enabled else None,
        created_by=user_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_auto_test_schedule(db: Session, schedule_id: int, *, payload) -> AutoTestSchedule:
    item = db.get(AutoTestSchedule, schedule_id)
    if not item:
        raise ValueError("API test schedule not found")
    if item.archived_at:
        raise ValueError("Archived API test schedules cannot be updated")
    fields = payload.model_fields_set
    version_id = payload.version_id if "version_id" in fields else item.version_id
    environment_id = payload.environment_profile_id if "environment_profile_id" in fields else item.environment_profile_id
    _validated_schedule_inputs(db, project_id=item.project_id, version_id=version_id, environment_profile_id=environment_id)
    if "name" in fields:
        item.name = payload.name.strip()
    if "version_id" in fields:
        item.version_id = payload.version_id
    if "environment_profile_id" in fields:
        item.environment_profile_id = payload.environment_profile_id
    if "schedule" in fields:
        item.schedule = payload.schedule.strip()
        item.interval_seconds = _schedule_interval(item.schedule)
    if "timezone" in fields:
        item.timezone = payload.timezone.strip()
    if "timeout_seconds" in fields:
        item.timeout_seconds = payload.timeout_seconds
    if "enabled" in fields:
        item.enabled = payload.enabled
    item.next_run_at = utc_now() + timedelta(seconds=item.interval_seconds) if item.enabled else None
    db.commit()
    db.refresh(item)
    return item


def archive_auto_test_schedule(db: Session, schedule_id: int, *, user_id: int) -> AutoTestSchedule:
    item = db.get(AutoTestSchedule, schedule_id)
    if not item:
        raise ValueError("API test schedule not found")
    if not item.archived_at:
        item.enabled = False
        item.next_run_at = None
        item.archived_at = utc_now()
        item.archived_by = user_id
        db.commit()
        db.refresh(item)
    return item


def create_scheduled_auto_test_execution(db: Session, schedule: AutoTestSchedule, *, created_by: int | None = None) -> AutoTestExecution:
    _validated_schedule_inputs(
        db,
        project_id=schedule.project_id,
        version_id=schedule.version_id,
        environment_profile_id=schedule.environment_profile_id,
    )
    execution = AutoTestExecution(
        project_id=schedule.project_id,
        version_id=schedule.version_id,
        environment_profile_id=schedule.environment_profile_id,
        schedule_id=schedule.id,
        status="queued",
        timeout_seconds=schedule.timeout_seconds,
        aggregate={},
        result={},
        created_by=created_by if created_by is not None else schedule.created_by,
    )
    db.add(execution)
    db.flush()
    schedule.last_run_at = utc_now()
    return execution


def enqueue_due_auto_test_schedules(db: Session) -> int:
    from app.services.job_service import enqueue_job

    now = utc_now()
    schedules = db.query(AutoTestSchedule).filter(
        AutoTestSchedule.enabled == True,
        AutoTestSchedule.archived_at.is_(None),
        AutoTestSchedule.next_run_at <= now,
    ).with_for_update(skip_locked=True).all()
    queued = 0
    for schedule in schedules:
        try:
            execution = create_scheduled_auto_test_execution(db, schedule)
        except ValueError:
            schedule.enabled = False
            schedule.next_run_at = None
            continue
        enqueue_job(
            db,
            "auto_test.execute_project",
            {"execution_id": execution.id},
            created_by=schedule.created_by,
            max_attempts=1,
            run_inline=False,
            dedupe_key=f"auto_test.execute_project:{execution.id}",
        )
        schedule.next_run_at = now + timedelta(seconds=schedule.interval_seconds)
        queued += 1
    db.commit()
    return queued


def propose_ai_file_changes(db: Session, *, project: AutoTestProject, version: AutoTestGenerationVersion, prompt: str) -> AIChangeProposalOut:
    from app.services.automation_memory_service import search_automation_memories
    from app.services.auto_test_storage import validate_pytest_files
    from app.services.rag_service import rag_service
    from app.services.ui_script_storage import safe_relative

    files = load_version_files(version)
    source_files = {path: content for path, content in files.items() if path.endswith((".py", ".ini", ".toml", ".json", ".yaml", ".yml"))}
    if len(source_files) > 30 or sum(len(value.encode("utf-8")) for value in source_files.values()) > 512 * 1024:
        raise ValueError("Project is too large for an AI changeset; select and edit files directly")
    memories = search_automation_memories(
        db,
        automation_type="api",
        resource_type="auto_test_project",
        resource_id=project.id,
        query=prompt,
    )
    context = [
        {"id": memory.id, "problem": memory.problem, "strategy": memory.strategy, "scope": memory.scope}
        for memory in memories
    ]
    messages = [
        (
            "system",
            "You modify pytest API automation projects. Return only a JSON object matching target_json_schema. "
            "Use relative POSIX paths, provide complete UTF-8 file contents, and never include secrets. "
            "Keep changes minimal and executable. A null content deletes a file.",
        ),
        ("human", json.dumps({"request": prompt, "files": source_files, "verified_experience": context, "target_json_schema": AIChangeProposal.model_json_schema()}, ensure_ascii=False)),
    ]
    try:
        response = rag_service.get_structured_llm(AIChangeProposal).invoke(messages)
        proposal = response if isinstance(response, AIChangeProposal) else AIChangeProposal.model_validate(response)
    except Exception as exc:
        raise ValueError("AI could not produce a valid structured changeset") from exc
    candidate = dict(files)
    for change in proposal.changes:
        path = safe_relative(change.path)
        if change.content is None:
            candidate.pop(path, None)
        else:
            candidate[path] = change.content
    candidate = validate_pytest_files(candidate, strict_requirements=project.document_type == "pytest")
    validation = validate_generated_files(candidate, [], [])
    if validation["status"] != "passed":
        raise ValueError("AI changeset did not pass static validation")
    return AIChangeProposalOut(
        **proposal.model_dump(),
        expected_source_hash=(version.generation_manifest or {}).get("source_hash", ""),
        validation=validation,
        memories_used=[memory.id for memory in memories],
    )


def _previous_scenarios(db: Session, version: AutoTestGenerationVersion) -> list[dict[str, Any]]:
    if not version.base_version_id:
        return []
    base = db.query(AutoTestGenerationVersion).filter(AutoTestGenerationVersion.id == version.base_version_id).first()
    if not base or not base.generation_manifest:
        return []
    return list(base.generation_manifest.get("scenario_plans", []))


def generate_project_version(db: Session, version_id: int) -> AutoTestGenerationVersion:
    version = db.query(AutoTestGenerationVersion).filter(AutoTestGenerationVersion.id == version_id).first()
    if not version:
        raise ValueError("生成版本不存在")
    project = db.query(AutoTestProject).filter(AutoTestProject.id == version.project_id).first()
    if not project:
        raise ValueError("脚本项目不存在")
    version.status = "generating"
    version.error_message = None
    db.commit()

    try:
        all_operations = project.normalized_spec.get("operations", [])
        operation_by_key = {item["operation_key"]: item for item in all_operations}
        operations = [operation_by_key[key] for key in version.selected_operation_keys if key in operation_by_key]
        missing = sorted(set(version.selected_operation_keys) - set(operation_by_key))
        if missing:
            raise ValueError(f"接口选择已失效: {', '.join(missing[:5])}")

        regenerate_keys = set(version.regenerate_operation_keys or version.selected_operation_keys)
        previous = [
            item for item in _previous_scenarios(db, version)
            if item.get("operation_key") not in regenerate_keys
        ]
        targets = [item for item in operations if item["operation_key"] in regenerate_keys]
        base_scenarios = [_base_scenario(operation) for operation in targets]
        ai_targets = [operation for operation in targets if _requires_ai_scenarios(version, operation)]
        ai_skipped_operation_keys = sorted(
            operation["operation_key"] for operation in targets if operation not in ai_targets
        )
        ai_result = _generate_ai_scenarios(db, version, ai_targets)
        if len(ai_result) == 2:
            ai_scenarios, warnings = ai_result
            ai_diagnostics = []
        else:
            ai_scenarios, warnings, ai_diagnostics = ai_result
        scenarios, duplicate_count = _deduplicate_scenarios([*previous, *base_scenarios, *ai_scenarios])
        files = _build_files(project, version, operations, scenarios)
        validation = validate_generated_files(files, version.selected_operation_keys, scenarios)
        manifest = {
            "schema_version": 1,
            "project_id": project.id,
            "version_id": version.id,
            "version_number": version.version_number,
            "client_type": version.client_type,
            "selected_operation_keys": version.selected_operation_keys,
            "regenerated_operation_keys": sorted(regenerate_keys),
            "scenario_plans": scenarios,
            "files": _file_manifest(files),
            "warnings": warnings,
            "ai_diagnostics": ai_diagnostics,
            "ai_skipped_operation_keys": ai_skipped_operation_keys,
            "deduplication": {"removed_scenarios": duplicate_count},
            "validation": validation,
            "source_hash": source_hash(files),
        }
        manifest_entry = {
            "id": hashlib.sha256(b"generation_manifest.json").hexdigest()[:20],
            "path": "generation_manifest.json",
            "size": 0,
            "language": "json",
        }
        manifest["files"].append(manifest_entry)
        for _ in range(2):
            files["generation_manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            manifest_entry["size"] = len(files["generation_manifest.json"].encode("utf-8"))
        artifact = _artifact_directory(project.id, version.version_number)
        _write_files(artifact, files)

        version.generation_manifest = manifest
        version.validation_results = validation
        version.artifact_path = str(artifact)
        version.operation_count = len(operations)
        version.test_count = validation["summary"]["tests"]
        validation_warnings = sum(item.get("severity") == "warning" for item in validation["issues"])
        version.warning_count = len(warnings) + validation_warnings
        if validation["status"] == "failed":
            version.status = "failed"
            version.error_message = "静态校验未通过"
        elif version.warning_count:
            version.status = "generated_with_warnings"
        else:
            version.status = "completed"
        project.latest_version_id = version.id
        db.commit()
        db.refresh(version)
        _prune_versions(db, project.id)
        return version
    except Exception as exc:
        db.rollback()
        version = db.query(AutoTestGenerationVersion).filter(AutoTestGenerationVersion.id == version_id).first()
        if version:
            version.status = "failed"
            version.error_message = str(exc)[:2000]
            db.commit()
        raise


def _prune_versions(db: Session, project_id: int) -> None:
    versions = (
        db.query(AutoTestGenerationVersion)
        .filter(AutoTestGenerationVersion.project_id == project_id)
        .order_by(AutoTestGenerationVersion.version_number.desc())
        .all()
    )
    for old in versions[settings.AUTO_TEST_MAX_VERSIONS :]:
        if old.artifact_path:
            try:
                path = resolve_managed_file(old.artifact_path, [settings.UPLOAD_DIR])
                if path.is_dir():
                    shutil.rmtree(path)
            except (OSError, ValueError):
                logger.warning(f"Failed to remove old auto-test artifact version={old.id}")
        db.delete(old)
    db.commit()


def delete_project(db: Session, project: AutoTestProject) -> None:
    source_path = project.source_path
    artifact_root = Path(settings.UPLOAD_DIR).resolve() / "auto_test_projects" / str(project.id)
    execution_artifacts = [
        item.artifact_path
        for item in db.query(AutoTestExecution.artifact_path)
        .filter(AutoTestExecution.project_id == project.id, AutoTestExecution.artifact_path.is_not(None))
        .all()
        if item.artifact_path
    ]
    memory_ids = [
        f"automation-memory-{item.id}"
        for item in db.query(AutomationMemory.id)
        .filter(AutomationMemory.resource_type == "auto_test_project", AutomationMemory.resource_id == project.id)
        .all()
    ]
    db.query(AutoTestExecution).filter(AutoTestExecution.project_id == project.id).delete(synchronize_session=False)
    db.query(AutoTestSchedule).filter(AutoTestSchedule.project_id == project.id).delete(synchronize_session=False)
    db.query(AutomationMemory).filter(
        AutomationMemory.resource_type == "auto_test_project",
        AutomationMemory.resource_id == project.id,
    ).delete(synchronize_session=False)
    db.delete(project)
    db.commit()
    for path in (Path(source_path), artifact_root, *(Path(item).parent for item in execution_artifacts)):
        try:
            safe = resolve_managed_file(str(path), [settings.UPLOAD_DIR])
            if safe.is_dir():
                shutil.rmtree(safe)
            else:
                safe.unlink(missing_ok=True)
        except (OSError, ValueError):
            logger.warning(f"Failed to remove auto-test managed path: {path}")
    if memory_ids:
        try:
            from app.services.rag_service import rag_service

            rag_service.vectorstore.delete(ids=memory_ids)
            rag_service.vectorstore.persist()
        except Exception:
            logger.warning("Failed to remove auto-test project experience vectors project=%s", project.id)
