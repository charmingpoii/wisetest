import io
import json
import zipfile
from unittest.mock import patch

from app.db.models import TestCaseRuleTemplate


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
    assert "assert response.status_code" in response.json()["data"]["content"]
    assert authorized_client.get(
        f"/auto-test/projects/{project['id']}/versions/{version['id']}/files/not-a-file"
    ).status_code == 404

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


def test_upload_returns_service_unavailable_when_storage_is_not_writable(authorized_client):
    with patch("app.api.auto_test.save_managed_upload", side_effect=PermissionError("read-only volume")):
        response = _upload(authorized_client, name="storage failure")

    assert response.status_code == 503
    assert "上传存储当前不可写" in response.json()["detail"]
