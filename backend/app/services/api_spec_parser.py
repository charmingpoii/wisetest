import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


class ApiSpecError(ValueError):
    pass


def _operation_key(method: str, path: str, identity: str = "") -> str:
    digest = hashlib.sha256(f"{method.upper()}\n{path}\n{identity}".encode("utf-8")).hexdigest()[:16]
    return f"{method.lower()}_{digest}"


def _load_document(path: str) -> dict[str, Any]:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ApiSpecError(f"无法读取接口文档: {exc}") from exc
    try:
        data = json.loads(text) if source.suffix.lower() == ".json" else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ApiSpecError(f"接口文档格式无效: {exc}") from exc
    if not isinstance(data, dict):
        raise ApiSpecError("接口文档根节点必须是对象")
    return data


def _resolve_pointer(document: dict[str, Any], pointer: str) -> Any:
    if not pointer.startswith("#/"):
        raise ApiSpecError("仅支持文档内本地 $ref")
    current: Any = document
    for raw in pointer[2:].split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or key not in current:
            raise ApiSpecError(f"无法解析 $ref: {pointer}")
        current = current[key]
    return current


def _resolve_refs(value: Any, document: dict[str, Any], stack: tuple[str, ...] = ()) -> Any:
    if isinstance(value, list):
        return [_resolve_refs(item, document, stack) for item in value]
    if not isinstance(value, dict):
        return value
    ref = value.get("$ref")
    if isinstance(ref, str):
        if ref in stack:
            return {"$ref": ref, "recursive": True}
        resolved = deepcopy(_resolve_pointer(document, ref))
        siblings = {key: item for key, item in value.items() if key != "$ref"}
        if siblings and isinstance(resolved, dict):
            resolved.update(siblings)
        return _resolve_refs(resolved, document, (*stack, ref))
    return {key: _resolve_refs(item, document, stack) for key, item in value.items()}


def _collect_examples(value: Any) -> list[Any]:
    examples: list[Any] = []
    if isinstance(value, dict):
        if "example" in value:
            examples.append(value["example"])
        raw_examples = value.get("examples")
        if isinstance(raw_examples, dict):
            for example in raw_examples.values():
                if isinstance(example, dict) and "value" in example:
                    examples.append(example["value"])
                else:
                    examples.append(example)
        for child in value.values():
            examples.extend(_collect_examples(child))
    elif isinstance(value, list):
        for child in value:
            examples.extend(_collect_examples(child))
    unique: list[Any] = []
    seen: set[str] = set()
    for example in examples:
        marker = json.dumps(example, sort_keys=True, ensure_ascii=False, default=str)
        if marker not in seen:
            seen.add(marker)
            unique.append(example)
    return unique[:20]


def _openapi_auth_schemes(document: dict[str, Any]) -> list[dict[str, Any]]:
    schemes = document.get("components", {}).get("securitySchemes", {})
    result = []
    for name, raw in schemes.items():
        scheme = _resolve_refs(raw, document)
        result.append(
            {
                "name": name,
                "type": scheme.get("type", "unknown"),
                "scheme": scheme.get("scheme"),
                "in": scheme.get("in"),
                "parameter_name": scheme.get("name"),
            }
        )
    return result


def _parse_openapi(document: dict[str, Any]) -> dict[str, Any]:
    version = str(document.get("openapi", ""))
    if not version.startswith(("3.0", "3.1")):
        raise ApiSpecError("仅支持 OpenAPI 3.0 或 3.1")
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise ApiSpecError("OpenAPI 文档缺少 paths 对象")

    warnings: list[dict[str, Any]] = []
    operations: list[dict[str, Any]] = []
    auth_schemes = _openapi_auth_schemes(document)
    global_security = document.get("security", [])
    servers = _resolve_refs(document.get("servers", []), document)
    server_variables = sorted(
        {
            match
            for server in servers
            if isinstance(server, dict)
            for match in re.findall(r"\{([^{}]+)\}", str(server.get("url", "")))
        }
    )

    for path, raw_path_item in paths.items():
        try:
            path_item = _resolve_refs(raw_path_item, document)
        except ApiSpecError as exc:
            warnings.append({"code": "unresolved_ref", "message": str(exc), "path": path})
            continue
        shared_parameters = path_item.get("parameters", []) if isinstance(path_item, dict) else []
        for method, raw_operation in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(raw_operation, dict):
                continue
            operation = _resolve_refs(raw_operation, document)
            tags = operation.get("tags") or ["未分组"]
            group = str(tags[0])
            identity = str(operation.get("operationId") or operation.get("summary") or "")
            key = _operation_key(method, str(path), identity)
            parameters = _resolve_refs([*shared_parameters, *operation.get("parameters", [])], document)
            request_body = _resolve_refs(operation.get("requestBody"), document)
            responses = _resolve_refs(operation.get("responses", {}), document)
            security = operation.get("security", global_security)
            variables = sorted(
                set(server_variables)
                | set(re.findall(r"\{([^{}]+)\}", str(path)))
                | {
                    str(parameter.get("name"))
                    for parameter in parameters
                    if isinstance(parameter, dict) and parameter.get("name")
                }
            )
            operations.append(
                {
                    "operation_key": key,
                    "operation_id": operation.get("operationId"),
                    "group": group,
                    "name": operation.get("summary") or operation.get("operationId") or f"{method.upper()} {path}",
                    "method": method.upper(),
                    "path": str(path),
                    "description": operation.get("description"),
                    "parameters": parameters,
                    "request_body": request_body,
                    "responses": responses,
                    "examples": _collect_examples({"parameters": parameters, "body": request_body, "responses": responses}),
                    "variables": variables,
                    "auth": security if isinstance(security, list) else [],
                    "servers": operation.get("servers", path_item.get("servers", servers)),
                }
            )
    if not operations:
        warnings.append({"code": "no_operations", "message": "文档中未发现可生成的接口"})
    return {
        "document_type": "openapi",
        "document_version": version,
        "title": document.get("info", {}).get("title") or "OpenAPI 项目",
        "operations": operations,
        "warnings": warnings,
        "auth_schemes": auth_schemes,
        "variables": server_variables,
    }


def _postman_auth(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, dict) or raw.get("type") in (None, "noauth"):
        return []
    auth_type = str(raw.get("type"))
    values = raw.get(auth_type, [])
    return [{"type": auth_type, "values": values if isinstance(values, list) else []}]


def _postman_url(raw: Any) -> tuple[str, list[dict[str, Any]], list[str]]:
    if isinstance(raw, str):
        text = raw
        query = []
    elif isinstance(raw, dict):
        text = str(raw.get("raw") or "/" + "/".join(str(part) for part in raw.get("path", [])))
        query = [item for item in raw.get("query", []) if isinstance(item, dict) and not item.get("disabled")]
    else:
        text, query = "/", []
    if isinstance(raw, dict) and raw.get("path"):
        without_host = "/" + "/".join(str(part) for part in raw["path"])
    else:
        without_host = re.sub(r"^https?://[^/]+", "", text).split("?", 1)[0]
        without_host = re.sub(r"^\{\{[^{}]+\}\}", "", without_host) or "/"
    variables = sorted(set(re.findall(r"\{\{([^{}]+)\}\}", text)))
    return without_host, query, variables


def _parse_postman(document: dict[str, Any]) -> dict[str, Any]:
    schema = str(document.get("info", {}).get("schema", ""))
    if "v2.1" not in schema and "2.1" not in schema:
        raise ApiSpecError("仅支持 Postman Collection 2.1")
    warnings: list[dict[str, Any]] = []
    if document.get("event"):
        warnings.append(
            {
                "code": "postman_script_ignored",
                "message": "Collection 级 Postman pre-request/test JavaScript 已忽略，不会导入、翻译或执行",
                "item": document.get("info", {}).get("name") or "Collection",
            }
        )
    operations: list[dict[str, Any]] = []
    collection_auth = _postman_auth(document.get("auth"))
    variables = [
        {"key": item.get("key"), "value": item.get("value")}
        for item in document.get("variable", [])
        if isinstance(item, dict) and item.get("key")
    ]

    def visit(items: list[Any], folders: list[str], inherited_auth: list[dict[str, Any]]) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            item_events = item.get("event", [])
            if item_events:
                warnings.append(
                    {
                        "code": "postman_script_ignored",
                        "message": "Postman pre-request/test JavaScript 已忽略，不会导入、翻译或执行",
                        "item": item.get("name") or "未命名项",
                    }
                )
            if isinstance(item.get("item"), list):
                folder_auth = _postman_auth(item.get("auth")) or inherited_auth
                visit(item["item"], [*folders, str(item.get("name") or "未命名文件夹")], folder_auth)
                continue
            request = item.get("request")
            if not isinstance(request, dict):
                continue
            method = str(request.get("method") or "GET").upper()
            path, query, url_variables = _postman_url(request.get("url"))
            group = " / ".join(folders) or "未分组"
            name = str(item.get("name") or f"{method} {path}")
            headers = [header for header in request.get("header", []) if isinstance(header, dict) and not header.get("disabled")]
            body = request.get("body") if isinstance(request.get("body"), dict) else None
            auth = _postman_auth(request.get("auth")) or inherited_auth
            operations.append(
                {
                    "operation_key": _operation_key(method, path, "/".join([*folders, name])),
                    "group": group,
                    "name": name,
                    "method": method,
                    "path": path,
                    "description": request.get("description"),
                    "parameters": [
                        {"name": item.get("key"), "in": "query", "example": item.get("value"), "required": False}
                        for item in query
                        if item.get("key")
                    ]
                    + [
                        {"name": item.get("key"), "in": "header", "example": item.get("value"), "required": False}
                        for item in headers
                        if item.get("key")
                    ],
                    "request_body": body,
                    "responses": {},
                    "examples": _collect_examples(body),
                    "variables": url_variables,
                    "auth": auth,
                }
            )

    visit(document.get("item", []), [], collection_auth)
    if not operations:
        warnings.append({"code": "no_operations", "message": "Collection 中未发现可生成的请求"})
    auth_types = sorted({auth["type"] for operation in operations for auth in operation.get("auth", [])})
    return {
        "document_type": "postman",
        "document_version": "2.1",
        "title": document.get("info", {}).get("name") or "Postman 项目",
        "operations": operations,
        "warnings": warnings,
        "auth_schemes": [{"name": item, "type": item} for item in auth_types],
        "variables": variables,
    }


def parse_api_document(path: str) -> dict[str, Any]:
    document = _load_document(path)
    if "openapi" in document:
        return _parse_openapi(document)
    schema = str(document.get("info", {}).get("schema", ""))
    if "postman" in schema.lower() or "v2.1" in schema:
        return _parse_postman(document)
    raise ApiSpecError("无法识别文档类型，仅支持 OpenAPI 3.0/3.1 或 Postman Collection 2.1")
