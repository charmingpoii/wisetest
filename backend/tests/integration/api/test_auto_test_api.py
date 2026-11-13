import io
import json
import zipfile
from unittest.mock import patch

from app.db.models import AutoTestExecution, AutoTestSchedule, BackgroundJob, TestCaseRuleTemplate


OPENAPI = {
    "openapi": "3.1.0",
    "info": {"title": "Pet API", "version": "1.0"},
    "components": {
        "securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer"}},
        "schemas": {"Pet": {"type": "object", "properties": {"id": {"type": "integer"}}}},
    },
    "security": [{"bearerAuth": []}],
    "paths": {
        "/pets/{petId}": {
            "get": {
                "tags": ["Pets"],
                "summary": "Get pet",
                "parameters": [
                    {"name": "petId", "in": "path", "required": True, "schema": {"type": "integer", "example": 7}}
                ],
                "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}}}},
            }
        }
    },
}


def _upload(authorized_client, name="Pet scripts"):
    return authorized_client.post(
        "/auto-test/projects",
        data={"name": name},
        files={"file": ("openapi.json", json.dumps(OPENAPI).encode("utf-8"), "application/json")},
    )


def test_upload_parse_list_and_delete_project(authorized_client):
    response = _upload(authorized_client)
    assert response.status_code == 200, response.text
    project = response.json()["data"]
    assert project["document_type"] == "openapi"
    assert project["operation_count"] == 1
    assert project["operations"][0]["group"] == "Pets"
    assert project["auth_schemes"][0]["scheme"] == "bearer"

    response = authorized_client.get("/auto-test/projects")
    assert response.status_code == 200
    assert response.json()["data"]["total"] == 1
    assert response.json()["data"]["items"][0]["operations"] == []

    response = authorized_client.delete(f"/auto-test/projects/{project['id']}")
    assert response.status_code == 200
    assert authorized_client.get(f"/auto-test/projects/{project['id']}").status_code == 404


def test_generate_preview_and_download_version(authorized_client, db_session):
    options = authorized_client.get("/auto-test/projects/generation-options")
    assert options.status_code == 200
    assert options.json()["data"]["rules"]
    assert options.json()["data"]["limits"] == {
        "max_operations": 100,
        "max_spec_size": 2 * 1024 * 1024,
        "ai_batch_size": 10,
        "max_versions": 5,
    }
    project = _upload(authorized_client).json()["data"]
    rule = db_session.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.purpose.in_(["api_automation", "both"])).first()
    operation_key = project["operations"][0]["operation_key"]
    response = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions",
        json={
            "selected_operation_keys": [operation_key],
            "client_type": "httpx",
            "auth_config": {"type": "bearer", "token_env": "API_TOKEN"},
            "rule_template_id": rule.id,
            "skill_ids": [],
            "supplement": "Cover not-found cases without real credentials",
        },
    )
    assert response.status_code == 200, response.text
    version = response.json()["data"]
    assert version["status"] in {"completed", "generated_with_warnings"}
    assert version["validation_results"]["status"] == "passed"

    files = version["generation_manifest"]["files"]
    test_file = next(item for item in files if item["path"].startswith("tests/test_"))
    response = authorized_client.get(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/files/{test_file['id']}"
    )
    assert response.status_code == 200
    original_content = response.json()["data"]["content"]
    assert "assert response.status_code" in original_content
    assert authorized_client.get(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/files/not-a-file"
    ).status_code == 404

    changed = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/changesets",
        json={
            "expected_source_hash": version["generation_manifest"]["source_hash"],
            "description": "Online edit generated script",
            "changes": [{"path": test_file["path"], "content": original_content.replace("assert response.status_code", "assert response.status_code")}],
        },
    )
    assert changed.status_code == 400

    revised_content = original_content.replace("assert response.status_code", "# online edit\n    assert response.status_code", 1)
    changed = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/changesets",
        json={
            "expected_source_hash": version["generation_manifest"]["source_hash"],
            "description": "Online edit generated script",
            "changes": [{"path": test_file["path"], "content": revised_content}],
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["generation_manifest"]["origin"] == "edited"

    response = authorized_client.get(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/download"
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
    assert "generation_manifest.json" in names
    assert "README.md" in names
    assert ".env.example" in names
    assert all(".." not in name.split("/") for name in names)


def test_rejects_real_secret_fields_and_unknown_operations(authorized_client, db_session):
    project = _upload(authorized_client).json()["data"]
    rule = db_session.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.purpose.in_(["api_automation", "both"])).first()
    response = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions",
        json={
            "selected_operation_keys": ["unknown"],
            "client_type": "requests",
            "auth_config": {"type": "bearer", "token_env": "TOKEN", "token": "real-secret"},
            "rule_template_id": rule.id,
            "skill_ids": [],
        },
    )
    assert response.status_code in {400, 422}


def test_import_and_edit_pytest_project(authorized_client):
    source = "import httpx\n\ndef test_health():\n    response = httpx.Response(200)\n    assert response.status_code == 200\n"
    response = authorized_client.post(
        "/auto-test/projects/import-scripts",
        data={"name": "Imported API tests"},
        files={"file": ("test_health.py", source, "text/x-python")},
    )
    assert response.status_code == 200, response.text
    project = response.json()["data"]
    assert project["document_type"] == "pytest"
    versions = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]["items"]
    original = versions[0]
    assert original["generation_manifest"]["origin"] == "imported"
    file_entry = original["generation_manifest"]["files"][0]
    preview = authorized_client.get(f"/auto-test/projects/{project['id']}/versions/{original['id']}/files/{file_entry['id']}")
    assert preview.status_code == 200
    assert preview.json()["data"]["content"] == source

    revised = source.replace("== 200", "in {200, 204}")
    changed = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{original['id']}/changesets",
        json={
            "expected_source_hash": original["generation_manifest"]["source_hash"],
            "description": "Accept no-content responses",
            "changes": [{"path": "test_health.py", "content": revised}],
        },
    )
    assert changed.status_code == 200, changed.text
    edited = changed.json()["data"]
    assert edited["version_number"] == 2
    assert edited["base_version_id"] == original["id"]
    assert edited["generation_manifest"]["origin"] == "edited"
    assert edited["generation_manifest"]["source_hash"] != original["generation_manifest"]["source_hash"]
    conflict = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{original['id']}/changesets",
        json={"expected_source_hash": "0" * 64, "changes": [{"path": "test_health.py", "content": revised}]},
    )
    assert conflict.status_code == 409


def test_ai_changes_are_reviewed_before_creating_a_version(authorized_client):
    source = "def test_health():\n    assert 200 == 200\n"
    project = authorized_client.post(
        "/auto-test/projects/import-scripts",
        data={"name": "AI editable"},
        files={"file": ("test_health.py", source)},
    ).json()["data"]
    version = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]["items"][0]
    from app.schemas.auto_test import AIChangeProposal
    from app.services.rag_service import rag_service

    structured = rag_service.get_structured_llm.return_value
    structured.invoke.return_value = AIChangeProposal(
        explanation="Accept either successful response",
        changes=[{"path": "test_health.py", "content": "def test_health():\n    assert 200 in {200, 204}\n", "reason": "Support no-content success"}],
    )
    response = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/ai-changes",
        json={"prompt": "Accept 204 as a successful health response"},
    )
    assert response.status_code == 200, response.text
    proposal = response.json()["data"]
    messages = structured.invoke.call_args.args[0]
    assert 'JSON' in messages[0][1]
    assert json.loads(messages[1][1])['target_json_schema']['required'] == ['explanation', 'changes']
    assert proposal["expected_source_hash"] == version["generation_manifest"]["source_hash"]
    assert proposal["validation"]["status"] == "passed"
    unchanged = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]
    assert unchanged["total"] == 1


def test_pytest_zip_import_rejects_unsafe_paths_and_unlocked_dependencies(authorized_client):
    unsafe = io.BytesIO()
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr("../test_escape.py", "def test_escape(): assert True")
    response = authorized_client.post(
        "/auto-test/projects/import-scripts", data={"name": "Unsafe"}, files={"file": ("tests.zip", unsafe.getvalue())}
    )
    assert response.status_code == 400


def test_validated_pytest_version_can_queue_isolated_execution(authorized_client, db_session):
    source = "def test_health():\n    assert True\n"
    project = authorized_client.post(
        "/auto-test/projects/import-scripts",
        data={"name": "Executable API tests"},
        files={"file": ("test_health.py", source)},
    ).json()["data"]
    version = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]["items"][0]
    environment = authorized_client.post(
        "/ui-test/environments",
        json={"name": "API staging", "variables": {"BASE_URL": "https://example.com"}, "allowed_hosts": ["example.com"]},
    ).json()["data"]
    response = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/executions",
        json={"environment_profile_id": environment["id"], "timeout_seconds": 120},
    )
    assert response.status_code == 200, response.text
    execution = response.json()["data"]
    assert execution["status"] == "queued"
    stored = db_session.get(AutoTestExecution, execution["id"])
    assert stored.version_id == version["id"]
    assert db_session.get(BackgroundJob, execution["job_id"]).task_type == "auto_test.execute_project"
    fetched = authorized_client.get(f"/auto-test/projects/{project['id']}/executions/{execution['id']}")
    assert fetched.status_code == 200

    stored.status = "passed"
    stored.aggregate = {"total": 1, "passed": 1, "failed": 0}
    db_session.commit()
    remembered = authorized_client.post(
        f"/auto-test/projects/{project['id']}/executions/{execution['id']}/memory",
        json={"problem": "Health endpoint sometimes returns no content", "strategy": "Accept both 200 and 204 after checking the response contract"},
    )
    assert remembered.status_code == 200, remembered.text
    memory = remembered.json()["data"]
    assert memory["scope"] == "project"
    assert memory["verification"]["static_validation"]["status"] == "passed"
    assert memory["verification"]["isolated_execution"]["status"] == "passed"
    assert memory["verification"]["human_evaluation"]["status"] == "accepted"
    listed = authorized_client.get(f"/auto-test/projects/{project['id']}/memories")
    assert listed.status_code == 200
    assert listed.json()["data"]["items"][0]["id"] == memory["id"]
    published = authorized_client.post(f"/auto-test/projects/{project['id']}/memories/{memory['id']}/publish")
    assert published.status_code == 200
    assert published.json()["data"]["scope"] == "team"

    unlocked = io.BytesIO()
    with zipfile.ZipFile(unlocked, "w") as archive:
        archive.writestr("test_api.py", "def test_api(): assert True")
        archive.writestr("requirements.txt", "httpx==0.27.0\n")
    response = authorized_client.post(
        "/auto-test/projects/import-scripts", data={"name": "Unlocked"}, files={"file": ("tests.zip", unlocked.getvalue())}
    )
    assert response.status_code == 400

    deleted = authorized_client.delete(f"/auto-test/projects/{project['id']}")
    assert deleted.status_code == 200, deleted.text
    assert authorized_client.get(f"/auto-test/projects/{project['id']}").status_code == 404


def test_api_execution_preserves_sandbox_failure_category(authorized_client, db_session, monkeypatch):
    from app.services.auto_test_service import execute_api_test_task
    from app.services.ui_script_executor import SandboxError

    project = authorized_client.post(
        "/auto-test/projects/import-scripts",
        data={"name": "Sandbox failure"},
        files={"file": ("test_health.py", "def test_health():\n    assert True\n")},
    ).json()["data"]
    version = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]["items"][0]
    environment = authorized_client.post(
        "/ui-test/environments",
        json={"name": "Unavailable sandbox", "variables": {}, "allowed_hosts": ["example.com"]},
    ).json()["data"]
    execution = authorized_client.post(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/executions",
        json={"environment_profile_id": environment["id"], "timeout_seconds": 120},
    ).json()["data"]

    def fail_sandbox(*args, **kwargs):
        raise SandboxError("runner image unavailable")

    monkeypatch.setattr("app.services.auto_test_executor.execute_pytest_project", fail_sandbox)
    result = execute_api_test_task(db_session, execution["id"])

    assert result.status == "infrastructure_error"
    assert result.error_category == "sandbox_or_environment"
    assert "runner image unavailable" in result.result["logs"]


def test_api_schedule_can_create_run_toggle_and_archive(authorized_client, db_session):
    project = authorized_client.post(
        "/auto-test/projects/import-scripts",
        data={"name": "Scheduled API tests"},
        files={"file": ("test_health.py", "def test_health():\n    assert True\n")},
    ).json()["data"]
    version = authorized_client.get(f"/auto-test/projects/{project['id']}/versions").json()["data"]["items"][0]
    environment = authorized_client.post(
        "/ui-test/environments",
        json={"name": "Scheduled API env", "variables": {}, "allowed_hosts": ["example.com"]},
    ).json()["data"]

    created = authorized_client.post(
        "/auto-test/projects/schedules",
        json={
            "project_id": project["id"],
            "version_id": version["id"],
            "environment_profile_id": environment["id"],
            "name": "Hourly API regression",
            "schedule": "@every 3600",
            "timezone": "Asia/Shanghai",
            "timeout_seconds": 120,
            "enabled": True,
        },
    )
    assert created.status_code == 200, created.text
    schedule = created.json()["data"]
    assert schedule["project_name"] == project["name"]
    assert schedule["version_number"] == version["version_number"]
    assert schedule["next_run_at"]

    listed = authorized_client.get("/auto-test/projects/schedules")
    assert listed.status_code == 200
    assert listed.json()["data"]["items"][0]["id"] == schedule["id"]

    run = authorized_client.post(f"/auto-test/projects/schedules/{schedule['id']}/run")
    assert run.status_code == 200, run.text
    execution = db_session.get(AutoTestExecution, run.json()["data"]["id"])
    assert execution.schedule_id == schedule["id"]
    assert db_session.get(BackgroundJob, run.json()["data"]["job_id"]).task_type == "auto_test.execute_project"

    disabled = authorized_client.patch(
        f"/auto-test/projects/schedules/{schedule['id']}",
        json={"enabled": False},
    )
    assert disabled.status_code == 200
    assert disabled.json()["data"]["next_run_at"] is None

    archived = authorized_client.delete(f"/auto-test/projects/schedules/{schedule['id']}")
    assert archived.status_code == 200
    assert archived.json()["data"]["archived_at"]
    assert db_session.get(AutoTestSchedule, schedule["id"]).enabled is False


def test_upload_returns_service_unavailable_when_storage_is_not_writable(authorized_client):
    with patch("app.api.auto_test.save_managed_upload", side_effect=PermissionError("read-only volume")):
        response = _upload(authorized_client, name="storage failure")

    assert response.status_code == 503
    assert "上传存储当前不可写" in response.json()["detail"]
