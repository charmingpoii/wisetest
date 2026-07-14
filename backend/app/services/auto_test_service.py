import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.logging import LOGGER as logger
from app.core.config import settings
from app.db.models import AutoTestReport
from app.db.session import SessionLocal
from app.services.audit_service import log_audit
from app.services.llm_usage_service import record_llm_usage


def _ensure_reports_dir() -> Path:
    reports_dir = Path(settings.UPLOAD_DIR) / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    return reports_dir


def _load_openapi(source: str) -> Dict[str, Any]:
    """Load OpenAPI spec from URL or local file path."""
    if source.startswith("http://") or source.startswith("https://"):
        import urllib.request

        with urllib.request.urlopen(source, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    path = Path(source)
    if not path.is_absolute():
        path = Path(settings.UPLOAD_DIR) / path
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _sanitize_filename(path: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", path.strip("/").replace("/", "_"))
    return s.strip("_") or "root"


def _write_conftest(scripts_dir: Path) -> Path:
    """Write a conftest.py with client/authorized_client fixtures into scripts_dir."""
    conftest = scripts_dir / "conftest.py"
    conftest.write_text(
        '''import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="function")
def client():
    """FastAPI TestClient backed by the running app and its configured database."""
    with TestClient(app) as _client:
        yield _client


@pytest.fixture(scope="function")
def authorized_client(client):
    """TestClient authenticated as the seeded super admin."""
    resp = client.post("/auth/login", json={"username": "admin", "password": "admin123"})
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    data = resp.json()
    token = data["data"]["token"]["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client
''',
        encoding="utf-8",
    )
    return conftest


def _call_llm_for_test_code(endpoint_prompt: str) -> str:
    from langchain.schema import HumanMessage, SystemMessage
    from app.services.rag_service import rag_service

    system = """你是一位资深的 Python 测试开发专家，擅长使用 FastAPI TestClient 和 pytest 编写接口集成测试。

请根据下面提供的 FastAPI OpenAPI 接口信息，生成一段可直接运行的 pytest 测试代码。

要求：
1. 使用 `client` fixture（TestClient 实例）发起请求。
2. 如果接口需要登录，使用 `authorized_client` fixture（已携带超级管理员 token）。
3. 覆盖正常路径：验证状态码为 200/201，并断言返回 JSON 的 `code` 字段为 200。
4. 覆盖至少一个异常场景：缺少必填参数、非法鉴权等。
5. 请求体/查询参数使用合理示例值，不要留空或占位符。
6. 只输出 Python 代码，不要输出 markdown 代码块标记、解释文字或多余的注释。
7. 测试函数命名使用 `test_<操作>_<资源>` 风格。
8. 文件上传接口使用 `io.BytesIO` 构造文件内容。
"""
    messages = [
        SystemMessage(content=system),
        HumanMessage(content=endpoint_prompt),
    ]
    start = time.perf_counter()
    response = rag_service.llm_gen.invoke(messages)
    latency_ms = int((time.perf_counter() - start) * 1000)
    try:
        with contextlib.closing(SessionLocal()) as usage_db:
            record_llm_usage(
                usage_db,
                outline_id=None,
                scene_index=None,
                request_type="auto_test",
                response=response,
                latency_ms=latency_ms,
            )
    except Exception as e:
        logger.info(f"[LLM_USAGE] failed to record auto_test usage: {e}")
    raw = response.content
    return re.sub(r"```python\s*|\s*```", "", raw).strip()


def _build_endpoint_prompt(path: str, method: str, operation: Dict[str, Any]) -> str:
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
    for code, resp in operation.get("responses", {}).items():
        lines.append(f"  - {code}: {resp.get('description', '')}")

    return "\n".join(lines)


def generate_tests_for_spec(spec: Dict[str, Any], scripts_dir: Path) -> List[Path]:
    """Generate one pytest file per OpenAPI path."""
    scripts_dir.mkdir(parents=True, exist_ok=True)
    (scripts_dir / "__init__.py").touch(exist_ok=True)
    _write_conftest(scripts_dir)

    generated: List[Path] = []
    for path, methods in spec.get("paths", {}).items():
        file_name = f"test_{_sanitize_filename(path)}.py"
        file_path = scripts_dir / file_name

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
            prompt = _build_endpoint_prompt(path, method, operation)
            code = _call_llm_for_test_code(prompt)
            parts.append(code)
            parts.append("")

        file_path.write_text("\n".join(parts), encoding="utf-8")
        generated.append(file_path)

    return generated


def _run_pytest(scripts_dir: Path) -> tuple[int, int, int, int, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Run generated tests and return (total, passed, failed, skipped, failures, errors)."""
    result_file = scripts_dir / f"pytest_result_{uuid.uuid4().hex}.json"
    cmd = [
        sys.executable, "-m", "pytest", str(scripts_dir),
        "-q", "--tb=short",
        "--json-report", f"--json-report-file={result_file}",
    ]

    try:
        subprocess.run(cmd, cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return 0, 0, 0, 0, [{"nodeid": "整体", "message": "运行超时"}], []

    total = passed = failed = skipped = 0
    failures: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    if result_file.exists():
        with open(result_file, "r", encoding="utf-8") as f:
            report = json.load(f)
        summary = report.get("summary", {})
        total = summary.get("total", 0)
        passed = summary.get("passed", 0)
        failed = summary.get("failed", 0)
        skipped = summary.get("skipped", 0)
        for test in report.get("tests", []):
            if test.get("outcome") == "failed":
                failures.append({
                    "nodeid": test.get("nodeid", ""),
                    "message": _extract_failure_message(test),
                })
        for error in report.get("errors", []):
            errors.append({
                "nodeid": error.get("nodeid", ""),
                "message": _extract_error_message(error),
            })
        try:
            result_file.unlink()
        except OSError:
            pass

    return total, passed, failed, skipped, failures, errors


def _extract_error_message(error: Dict[str, Any]) -> str:
    """Extract a concise error message from pytest-json report error entry."""
    try:
        return str(error["longrepr"][-1]) if isinstance(error.get("longrepr"), list) else str(error.get("longrepr"))
    except Exception:
        return "未知错误"


def _extract_failure_message(test: Dict[str, Any]) -> str:
    """Extract a concise failure message from pytest-json report test entry."""
    try:
        return test["call"]["longrepr"][-1] if isinstance(test["call"]["longrepr"], list) else str(test["call"]["longrepr"])
    except Exception:
        return "未知错误"


def _build_markdown_report(report: AutoTestReport, failures: List[Dict[str, Any]], errors: List[Dict[str, Any]]) -> str:
    lines = [
        f"# 自动化测试报告：{report.name}",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 来源：{report.source} ({report.source_path or 'N/A'})",
        f"- 状态：{report.status}",
        "",
        "## 统计",
        "",
        f"| 总数 | 通过 | 失败 | 跳过 |",
        f"| --- | --- | --- | --- |",
        f"| {report.total} | {report.passed} | {report.failed} | {report.skipped} |",
        "",
    ]

    if errors:
        lines.append("## 执行错误")
        lines.append("")
        for i, e in enumerate(errors, 1):
            lines.append(f"### {i}. {e['nodeid']}")
            lines.append("")
            lines.append(f"```text\n{e['message']}\n```")
            lines.append("")

    if failures:
        lines.append("## 失败详情")
        lines.append("")
        for i, f in enumerate(failures, 1):
            lines.append(f"### {i}. {f['nodeid']}")
            lines.append("")
            lines.append(f"```text\n{f['message']}\n```")
            lines.append("")

    if not failures and not errors:
        lines.append("## 失败详情")
        lines.append("")
        lines.append("无失败用例。")
        lines.append("")

    return "\n".join(lines)


def _build_html_report(report: AutoTestReport, failures: List[Dict[str, Any]], errors: List[Dict[str, Any]]) -> str:
    md = _build_markdown_report(report, failures, errors)
    try:
        import markdown
        html_body = markdown.markdown(md, extensions=["tables", "fenced_code"])
    except Exception:
        html_body = f"<pre>{md}</pre>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>自动化测试报告 - {report.name}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 960px; margin: 40px auto; padding: 0 20px; color: #333; }}
        h1 {{ color: #1a1a1a; }}
        h2 {{ border-bottom: 1px solid #eee; padding-bottom: 8px; }}
        table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background: #f5f5f5; }}
        pre {{ background: #f8f8f8; padding: 12px; border-radius: 4px; overflow-x: auto; }}
        .failed {{ color: #d32f2f; }}
    </style>
</head>
<body>
{html_body}
</body>
</html>"""


def create_auto_test_report(
    db: Session,
    name: str,
    source: str,
    source_path: Optional[str],
    user_id: Optional[int] = None,
) -> AutoTestReport:
    report = AutoTestReport(
        name=name,
        source=source,
        source_path=source_path,
        status="pending",
        created_by=user_id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def run_auto_test_report(db: Session, report_id: int) -> AutoTestReport:
    report = db.query(AutoTestReport).filter(AutoTestReport.id == report_id).first()
    if not report:
        raise ValueError("报告不存在")

    report.status = "running"
    db.commit()

    try:
        if report.source == "openapi.json":
            spec = _load_openapi(report.source_path or "")
        else:
            # For uploaded docs, we currently require an OpenAPI JSON source.
            raise ValueError("当前仅支持 openapi.json 来源")

        reports_dir = _ensure_reports_dir()
        scripts_dir = reports_dir / f"scripts_{report.id}_{uuid.uuid4().hex[:8]}"
        generate_tests_for_spec(spec, scripts_dir)
        report.scripts_path = str(scripts_dir)

        total, passed, failed, skipped, failures, errors = _run_pytest(scripts_dir)
        report.total = total
        report.passed = passed
        report.failed = failed
        report.skipped = skipped
        report.status = "completed" if failed == 0 and not errors else "failed"

        md_content = _build_markdown_report(report, failures, errors)
        html_content = _build_html_report(report, failures, errors)

        md_path = reports_dir / f"report_{report.id}.md"
        html_path = reports_dir / f"report_{report.id}.html"
        md_path.write_text(md_content, encoding="utf-8")
        html_path.write_text(html_content, encoding="utf-8")

        report.report_md_path = str(md_path)
        report.report_path = str(html_path)
    except Exception as e:
        report.status = "failed"
        report.error_message = str(e)

    db.commit()
    db.refresh(report)
    return report


def delete_auto_test_report(db: Session, report_id: int) -> bool:
    report = db.query(AutoTestReport).filter(AutoTestReport.id == report_id).first()
    if not report:
        return False

    # Clean up files
    for path_attr in ("scripts_path", "report_path", "report_md_path"):
        path = getattr(report, path_attr, None)
        if path and os.path.exists(path):
            try:
                if os.path.isdir(path):
                    import shutil
                    shutil.rmtree(path)
                else:
                    os.remove(path)
            except OSError:
                pass

    db.delete(report)
    db.commit()
    return True
