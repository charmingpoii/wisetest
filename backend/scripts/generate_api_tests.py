#!/usr/bin/env python3
"""Generate pytest integration tests from a FastAPI OpenAPI spec using LLM.

Usage:
    python scripts/generate_api_tests.py --openapi http://localhost:8000/openapi.json --out tests/generated/api
    python scripts/generate_api_tests.py --openapi tests/fixtures/openapi.json --out tests/generated/api
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Add backend root to path so we can import app modules.
BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))


SYSTEM_PROMPT = """你是一位资深的 Python 测试开发专家，擅长使用 FastAPI TestClient 和 pytest 编写接口集成测试。

请根据下面提供的 FastAPI OpenAPI 接口信息，生成一段可直接运行的 pytest 测试代码。

要求：
1. 使用 `client` fixture（TestClient 实例）发起请求，不要自己创建 client。
2. 如果接口需要登录，使用 `authorized_client` fixture（已携带超级管理员 token）。
3. 覆盖正常路径：验证状态码为 200/201，并断言返回 JSON 的 `code` 字段为 200。
4. 覆盖异常路径：缺少必填参数、非法鉴权等至少一个异常场景。
5. 请求体/查询参数使用合理示例值，不要留空或占位符。
6. 只输出 Python 代码，不要输出 markdown 代码块标记、解释文字或多余的注释。
7. 测试函数命名使用 `test_<操作>_<资源>` 风格。
8. 导入需要显式导入：from fastapi.testclient import TestClient
9. 文件上传接口使用 `io.BytesIO` 构造文件内容。

生成的代码将保存为 Python 文件，必须能够直接通过 pytest 运行。"""


def load_openapi(source: str) -> Dict[str, Any]:
    """Load OpenAPI spec from URL or local file path."""
    if source.startswith("http://") or source.startswith("https://"):
        import urllib.request

        with urllib.request.urlopen(source, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    path = Path(source)
    if not path.is_absolute():
        path = BACKEND_ROOT / path
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _build_endpoint_prompt(path: str, method: str, operation: Dict[str, Any], spec: Dict[str, Any]) -> str:
    """Build a concise prompt describing one endpoint."""
    lines = [
        f"Path: {path}",
        f"Method: {method.upper()}",
        f"Summary: {operation.get('summary', '')}",
        f"Description: {operation.get('description', '')}",
        "Parameters:",
    ]
    parameters = operation.get("parameters", [])
    if parameters:
        for p in parameters:
            schema = p.get("schema", {})
            lines.append(f"  - {p.get('in')} {p.get('name')}: {schema.get('type', 'any')} (required={p.get('required', False)})")
    else:
        lines.append("  (none)")

    request_body = operation.get("requestBody", {})
    if request_body:
        content = request_body.get("content", {})
        for media_type, body in content.items():
            schema = body.get("schema", {})
            lines.append(f"Request Body ({media_type}): {json.dumps(schema, ensure_ascii=False, indent=2)}")

    lines.append("Responses:")
    responses = operation.get("responses", {})
    for code, resp in responses.items():
        lines.append(f"  - {code}: {resp.get('description', '')}")

    return "\n".join(lines)


def _sanitize_filename(path: str) -> str:
    """Convert a path to a valid Python module name snippet."""
    s = re.sub(r"[^a-zA-Z0-9_]", "_", path.strip("/").replace("/", "_"))
    return s.strip("_") or "root"


def _call_llm(prompt: str) -> str:
    """Call the LLM structured-generation client and return raw text."""
    from langchain.schema import HumanMessage, SystemMessage
    from app.services.rag_service import rag_service

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=prompt),
    ]
    response = rag_service.llm_gen.invoke(messages)
    return response.content


def generate_test_for_endpoint(path: str, method: str, operation: Dict[str, Any], spec: Dict[str, Any]) -> str:
    """Generate pytest code for a single endpoint using LLM."""
    prompt = _build_endpoint_prompt(path, method, operation, spec)
    raw = _call_llm(prompt)

    # Strip markdown fences if the model produced them despite instructions.
    cleaned = re.sub(r"```python\s*|\s*```", "", raw).strip()
    return cleaned


def generate_all_tests(spec: Dict[str, Any], out_dir: Path, overwrite: bool = False) -> List[Path]:
    """Generate one test file per OpenAPI path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "__init__.py").touch(exist_ok=True)

    paths = spec.get("paths", {})
    generated: List[Path] = []

    for path, methods in paths.items():
        file_name = f"test_{_sanitize_filename(path)}.py"
        file_path = out_dir / file_name
        if file_path.exists() and not overwrite:
            print(f"[SKIP] {file_path} already exists")
            continue

        parts = [
            "import pytest",
            "from fastapi.testclient import TestClient",
            "",
            f"# Auto-generated tests for {path}",
            "",
        ]
        for method, operation in methods.items():
            if method == "parameters" or not isinstance(operation, dict):
                continue
            code = generate_test_for_endpoint(path, method, operation, spec)
            parts.append(code)
            parts.append("")

        file_path.write_text("\n".join(parts), encoding="utf-8")
        generated.append(file_path)
        print(f"[GEN] {file_path}")

    return generated


def main():
    parser = argparse.ArgumentParser(description="Generate pytest API tests from OpenAPI spec")
    parser.add_argument("--openapi", required=True, help="OpenAPI JSON URL or local file path")
    parser.add_argument("--out", default="tests/generated/api", help="Output directory for generated tests")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing generated files")
    args = parser.parse_args()

    spec = load_openapi(args.openapi)
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = BACKEND_ROOT / out_dir

    generated = generate_all_tests(spec, out_dir, overwrite=args.overwrite)
    print(f"\nGenerated {len(generated)} test file(s) in {out_dir}")

    if generated:
        print("\nRun them with:")
        print(f"  python -m pytest {out_dir.relative_to(BACKEND_ROOT) if out_dir.is_relative_to(BACKEND_ROOT) else out_dir} -v")


if __name__ == "__main__":
    main()
