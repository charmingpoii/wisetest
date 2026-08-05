import ast
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core.config import settings
from app.db.models import AutoTestGenerationVersion, AutoTestProject
from app.services.auto_test_service import generate_project_version, validate_generated_files


@pytest.mark.parametrize("client_type, dependency", [("httpx", "httpx"), ("requests", "requests")])
def test_generated_projects_pass_static_gate(db_session, tmp_path, monkeypatch, client_type, dependency):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    project = AutoTestProject(
        name="safe",
        document_type="openapi",
        source_name="openapi.json",
        source_path=str(tmp_path / "openapi.json"),
        source_size=10,
        normalized_spec={
            "operations": [
                {
                    "operation_key": "get_abc123",
                    "group": "Pets",
                    "name": "Get pet",
                    "method": "GET",
                    "path": "/pets/{petId}",
                    "parameters": [{"name": "petId", "in": "path", "required": True, "schema": {"type": "integer"}}],
                    "request_body": None,
                    "responses": {"200": {"description": "ok"}},
                    "examples": [],
                    "variables": ["petId"],
                    "auth": [],
                }
            ]
        },
        parse_warnings=[],
        auth_schemes=[],
        operation_count=1,
    )
    db_session.add(project)
    db_session.flush()
    version = AutoTestGenerationVersion(
        project_id=project.id,
        version_number=1,
        selected_operation_keys=["get_abc123"],
        regenerate_operation_keys=["get_abc123"],
        client_type=client_type,
        auth_config={"type": "none"},
        rule_snapshot={"content": "Return JSON plans"},
        skill_ids=[],
        skill_snapshots=[],
        operation_count=1,
    )
    db_session.add(version)
    db_session.commit()

    with patch("app.services.auto_test_service._generate_ai_scenarios", return_value=([], [])):
        result = generate_project_version(db_session, version.id)

    assert result.status == "completed"
    assert result.validation_results["status"] == "passed"
    artifact = Path(result.artifact_path)
    assert dependency in (artifact / "requirements.txt").read_text(encoding="utf-8")
    for source in artifact.rglob("*.py"):
        ast.parse(source.read_text(encoding="utf-8"))


def test_static_gate_rejects_dangerous_calls_and_missing_assertions():
    files = {
        "tests/test_bad.py": "import os\n\ndef test_bad():\n    os.system('whoami')\n",
    }
    result = validate_generated_files(files, ["get_one"], [])
    codes = {item["code"] for item in result["issues"]}
    assert result["status"] == "failed"
    assert {"dangerous_call", "empty_assertion", "missing_trace"}.issubset(codes)
