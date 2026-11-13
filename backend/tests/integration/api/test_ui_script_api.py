import io
import json
import stat
import zipfile

import pytest

from app.core.time import utc_now
from app.db.models import AutomationMemory, BackgroundJob, UITestEnvironmentProfile, UITestExecutionTask, UITestSchedule, UITestScriptVersion, User


def project_zip(extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("package.json", json.dumps({"name": "example", "version": "1.0.0"}))
        archive.writestr("package-lock.json", json.dumps({"lockfileVersion": 3, "packages": {"": {"name": "example", "version": "1.0.0"}}}))
        archive.writestr("tests/login.spec.ts", "import { test } from '@playwright/test'; test('login', async () => {});")
        for name, content in (extra or {}).items():
            if isinstance(name, str) and "\\" in name:
                info = zipfile.ZipInfo("placeholder")
                info.filename = name
                name = info
            archive.writestr(name, content)
    return buffer.getvalue()


def test_import_single_file_and_create_new_version(authorized_client):
    response = authorized_client.post("/ui-test/script-assets/import", data={"name": "Login"}, files={"file": ("login.spec.ts", "import { test } from '@playwright/test';")})
    assert response.status_code == 200, response.text
    asset = response.json()["data"]
    version = asset["versions"][0]
    assert version["status"] == "draft"
    assert version["validation_results"]["execution"] == "not_run"
    assert "bundle_path" not in version
    prefix = f"/ui-test/script-assets/{asset['id']}/versions/{version['id']}"
    source = authorized_client.get(prefix + "/files", params={"path": "login.spec.ts"})
    assert source.json()["data"]["source"].startswith("import")
    updated = authorized_client.post(prefix + "/source", json={"source": "// revised\nimport { test } from '@playwright/test';"})
    assert updated.status_code == 200, updated.text
    versions = updated.json()["data"]["versions"]
    assert [v["version_number"] for v in versions] == [1, 2]
    assert versions[0]["source_hash"] != versions[1]["source_hash"]
    assert authorized_client.get(prefix + "/files", params={"path": "../secret"}).status_code == 400


def test_pre_submit_mode_is_persisted_and_forbidden_click_is_rejected(authorized_client, db_session):
    safe = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Pre-submit check", "execution_mode": "pre_submit"},
        files={"file": ("check.spec.ts", "import { test } from '@playwright/test'; test('check', async ({ page }) => { await page.getByText('提交').isVisible(); });")},
    )
    assert safe.status_code == 200, safe.text
    safe_version = safe.json()["data"]["versions"][0]
    assert safe_version["execution_mode"] == "pre_submit"

    forbidden = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Forbidden pre-submit", "execution_mode": "pre_submit"},
        files={"file": ("forbidden.spec.ts", "import { test } from '@playwright/test'; test('bad', async ({ page }) => { await page.getByRole('button', { name: '提交' }).click(); });")},
    )
    assert forbidden.status_code == 200, forbidden.text
    version_id = forbidden.json()["data"]["versions"][0]["id"]
    version = db_session.get(UITestScriptVersion, version_id)
    user = db_session.get(User, version.created_by)
    from app.services.ui_script_service import build_script_version
    with pytest.raises(ValueError, match="forbidden submit"):
        build_script_version(db_session, version.asset_id, version.id, user=user)
    db_session.refresh(version)
    assert version.validation_results["pre_submit_guard"] == "failed"


def test_import_zip(authorized_client):
    response = authorized_client.post("/ui-test/script-assets/import", data={"name": "Project"}, files={"file": ("project.zip", project_zip())})
    assert response.status_code == 200, response.text
    version = response.json()["data"]["versions"][0]
    assert version["entrypoint"] == "tests/login.spec.ts"
    assert version["dependency_lock_hash"]
    assert len(version["file_manifest"]) == 3


def test_zip_changeset_creates_an_immutable_version(authorized_client):
    imported = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Editable project"},
        files={"file": ("project.zip", project_zip())},
    ).json()["data"]
    original = imported["versions"][0]
    prefix = f"/ui-test/script-assets/{imported['id']}/versions/{original['id']}"
    revised_source = "import { test } from '@playwright/test'; test('revised', async () => {});"
    response = authorized_client.post(
        prefix + "/changesets",
        json={
            "expected_source_hash": original["source_hash"],
            "description": "Revise login flow",
            "changes": [
                {"path": "tests/login.spec.ts", "content": revised_source},
                {"path": "tests/helper.ts", "content": "export const value = 1;"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    versions = response.json()["data"]["versions"]
    assert [item["version_number"] for item in versions] == [1, 2]
    assert versions[1]["source_hash"] != original["source_hash"]
    assert authorized_client.get(prefix + "/files", params={"path": "tests/login.spec.ts"}).json()["data"]["source"] != revised_source
    revised_prefix = f"/ui-test/script-assets/{imported['id']}/versions/{versions[1]['id']}"
    assert authorized_client.get(revised_prefix + "/files", params={"path": "tests/login.spec.ts"}).json()["data"]["source"] == revised_source

    conflict = authorized_client.post(
        prefix + "/changesets",
        json={"expected_source_hash": "0" * 64, "changes": [{"path": "tests/login.spec.ts", "content": revised_source}]},
    )
    assert conflict.status_code == 409


def test_zip_changeset_revalidates_project_security(authorized_client):
    imported = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Secure edits"},
        files={"file": ("project.zip", project_zip())},
    ).json()["data"]
    version = imported["versions"][0]
    prefix = f"/ui-test/script-assets/{imported['id']}/versions/{version['id']}/changesets"
    traversal = authorized_client.post(prefix, json={"expected_source_hash": version["source_hash"], "changes": [{"path": "../escape.ts", "content": "bad"}]})
    assert traversal.status_code == 400
    missing_lock = authorized_client.post(prefix, json={"expected_source_hash": version["source_hash"], "changes": [{"path": "package-lock.json", "content": None}]})
    assert missing_lock.status_code == 400


def test_ai_changes_are_proposed_before_a_new_draft_is_created(authorized_client, monkeypatch):
    imported = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "AI editable"},
        files={"file": ("login.spec.ts", "import { test } from '@playwright/test'; test('login', async () => {});")},
    ).json()["data"]
    version = imported["versions"][0]

    class StructuredLLM:
        def invoke(self, _messages):
            assert 'JSON' in _messages[0][1]
            payload = json.loads(_messages[1][1])
            assert payload['target_json_schema']['required'] == ['explanation', 'changes']
            return {
                "explanation": "Add a stable assertion",
                "changes": [{"path": "login.spec.ts", "content": "import { test, expect } from '@playwright/test'; test('login', async ({ page }) => { await expect(page).toHaveTitle(/Login/); });", "reason": "Verify the loaded page"}],
            }

    from app.services.rag_service import rag_service
    monkeypatch.setattr(rag_service, "get_structured_llm", lambda _schema: StructuredLLM())
    prefix = f"/ui-test/script-assets/{imported['id']}/versions/{version['id']}"
    proposal = authorized_client.post(prefix + "/ai-changes", json={"prompt": "Add a title assertion"})
    assert proposal.status_code == 200, proposal.text
    diff = proposal.json()["data"]
    assert diff["expected_source_hash"] == version["source_hash"]
    assert diff["validation"]["status"] == "passed"
    assert len(imported["versions"]) == 1

    confirmed = authorized_client.post(prefix + "/changesets", json={
        "expected_source_hash": diff["expected_source_hash"],
        "description": "Add a title assertion",
        "changes": [{"path": item["path"], "content": item["content"]} for item in diff["changes"]],
    })
    assert confirmed.status_code == 200, confirmed.text
    assert [item["version_number"] for item in confirmed.json()["data"]["versions"]] == [1, 2]


def test_memory_promotion_requires_all_three_quality_gates(authorized_client, db_session):
    imported = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Learning asset"},
        files={"file": ("learning.spec.ts", "import { test } from '@playwright/test';")},
    ).json()["data"]
    version = db_session.get(UITestScriptVersion, imported["versions"][0]["id"])
    version.status = "approved"
    version.validation_results = {"import": "passed", "build": "passed"}
    task = UITestExecutionTask(
        script_version_id=version.id,
        name="verified execution",
        case_version_ids=[],
        status="passed",
        aggregate={"total": 1, "passed": 1, "failed": 0},
        notification_status="sent",
        finished_at=utc_now(),
    )
    db_session.add(task)
    db_session.commit()
    response = authorized_client.post(
        f"/ui-test/script-assets/{imported['id']}/execution-tasks/{task.id}/memory",
        json={"problem": "The login assertion was unstable", "strategy": "Wait for the semantic heading before asserting navigation"},
    )
    assert response.status_code == 200, response.text
    memory = response.json()["data"]
    assert memory["verification"]["static_validation"]["status"] == "passed"
    assert memory["verification"]["isolated_execution"]["status"] == "passed"
    assert memory["verification"]["human_evaluation"]["status"] == "accepted"
    assert db_session.get(AutomationMemory, memory["id"]) is not None

    version.validation_results = {"import": "passed", "build": "failed"}
    second_task = UITestExecutionTask(
        script_version_id=version.id,
        name="invalid validation",
        case_version_ids=[],
        status="passed",
        aggregate={"total": 1, "passed": 1},
        notification_status="sent",
        finished_at=utc_now(),
    )
    db_session.add(second_task)
    db_session.commit()
    blocked = authorized_client.post(
        f"/ui-test/script-assets/{imported['id']}/execution-tasks/{second_task.id}/memory",
        json={"problem": "Should stay blocked", "strategy": "No promotion without build validation"},
    )
    assert blocked.status_code == 400
    assert "Static validation must pass" in blocked.text


@pytest.mark.parametrize("name", ["../outside.txt", "/absolute", "C:/drive.txt", "a\\b.txt", "node_modules/a.js", ".env", ".npmrc", "archive.zip", "CON", "test."])
def test_reject_unsafe_archives(authorized_client, name):
    response = authorized_client.post("/ui-test/script-assets/import", data={"name": "Unsafe"}, files={"file": ("project.zip", project_zip({name: "payload"}))})
    assert response.status_code == 400, response.text


def test_reject_symlink(authorized_client):
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    response = authorized_client.post("/ui-test/script-assets/import", data={"name": "Unsafe"}, files={"file": ("project.zip", project_zip({info: "/etc/passwd"}))})
    assert response.status_code == 400


def test_environment_secrets_are_encrypted_and_write_only(authorized_client, db_session):
    data = {"name": "Test", "variables": {"BASE_URL": "https://example.com"}, "secrets": {"TEST_PASSWORD": "do-not-return-this"}, "allowed_hosts": ["example.com"]}
    response = authorized_client.post("/ui-test/environments", json=data)
    assert response.status_code == 200, response.text
    assert "do-not-return-this" not in response.text
    item = response.json()["data"]
    assert item["secret_names"] == ["TEST_PASSWORD"]
    stored = db_session.get(UITestEnvironmentProfile, item["id"])
    assert "do-not-return-this" not in stored.secret_variables_encrypted
    from app.services.ui_script_service import decrypt_environment
    assert decrypt_environment(stored) == data["secrets"]
    data["secrets"] = {}
    updated = authorized_client.put(f"/ui-test/environments/{item['id']}", json=data)
    assert updated.json()["data"]["secret_names"] == ["TEST_PASSWORD"]
    data["remove_secrets"] = ["TEST_PASSWORD"]
    updated = authorized_client.put(f"/ui-test/environments/{item['id']}", json=data)
    assert updated.json()["data"]["secret_names"] == []


@pytest.mark.parametrize("variable", ["NODE_OPTIONS", "PATH", "HTTP_PROXY", "UI_TEST_INPUT_FILE", "PLAYWRIGHT_BROWSERS_PATH", "bad-name"])
def test_reserved_environment_variables_rejected(authorized_client, variable):
    response = authorized_client.post("/ui-test/environments", json={"name": "Bad", "variables": {variable: "value"}, "allowed_hosts": ["example.com"]})
    assert response.status_code == 422
    response = authorized_client.post("/ui-test/environments", json={"name": "Bad", "secrets": {variable: "value"}, "allowed_hosts": ["example.com"]})
    assert response.status_code == 422


def test_import_requires_permission(client):
    response = client.post("/ui-test/script-assets/import", data={"name": "Blocked"}, files={"file": ("x.spec.js", "test()")})
    assert response.status_code == 401


def test_script_lifecycle_queues_build_and_pins_run_environment(authorized_client, db_session):
    imported = authorized_client.post(
        "/ui-test/script-assets/import",
        data={"name": "Lifecycle"},
        files={"file": ("lifecycle.spec.ts", "import { test } from '@playwright/test';")},
    ).json()["data"]
    asset_id = imported["id"]
    version_id = imported["versions"][0]["id"]
    build = authorized_client.post(f"/ui-test/script-assets/{asset_id}/versions/{version_id}/build")
    assert build.status_code == 200, build.text
    assert db_session.get(BackgroundJob, build.json()["data"]["job_id"]).task_type == "ui_test.script_build"

    version = db_session.get(UITestScriptVersion, version_id)
    version.status = "review_pending"
    version.dependency_snapshot = {"volume": "ui-script-snapshot-example", "image_id": "sha256:example"}
    db_session.commit()
    approval = authorized_client.post(
        f"/ui-test/script-assets/{asset_id}/versions/{version_id}/approval",
        json={"decision": "approved"},
    )
    assert approval.status_code == 200, approval.text

    environment = authorized_client.post(
        "/ui-test/environments",
        json={"name": "Run target", "variables": {"BASE_URL": "https://example.com"}, "allowed_hosts": ["example.com"]},
    ).json()["data"]
    run = authorized_client.post(
        f"/ui-test/script-assets/{asset_id}/versions/{version_id}/execution-tasks",
        json={"environment_profile_id": environment["id"], "timeout_seconds": 120, "retries": 1},
    )
    assert run.status_code == 200, run.text
    task = run.json()["data"]
    assert task["script_version_id"] == version_id
    assert task["environment_profile_id"] == environment["id"]
    assert task["run"]["status"] == "queued"
    assert db_session.get(BackgroundJob, task["job_id"]).task_type == "ui_test.script_run"
    history = authorized_client.get(f"/ui-test/script-assets/{asset_id}/execution-tasks")
    assert history.status_code == 200, history.text
    assert history.json()["data"]["items"][0]["id"] == task["id"]

    schedule = authorized_client.post(
        f"/ui-test/script-assets/{asset_id}/versions/{version_id}/schedules",
        json={
            "name": "Nightly lifecycle",
            "environment_profile_id": environment["id"],
            "timeout_seconds": 120,
            "retries": 1,
            "schedule": "*/5 * * * *",
            "timezone": "Asia/Shanghai",
        },
    )
    assert schedule.status_code == 200, schedule.text
    item = schedule.json()["data"]
    assert item["script_version_id"] == version_id
    assert item["environment_profile_revision"] == environment["revision"]
    assert item["runner_config"] == {"timeout_seconds": 120, "retries": 1, "execution_mode": "standard"}
    assert item["next_run_at"]
    assert item.get("scenario_id") is None

    immediate = authorized_client.post(f"/ui-test/schedules/{item['id']}/run")
    assert immediate.status_code == 200, immediate.text
    assert immediate.json()["data"]["job_id"] is not None
    assert db_session.get(BackgroundJob, immediate.json()["data"]["job_id"]).task_type == "ui_test.script_run"
    manual_task = db_session.get(UITestExecutionTask, immediate.json()["data"]["id"])
    manual_task.status = "passed"
    manual_task.finished_at = utc_now()
    db_session.commit()

    stored_schedule = db_session.get(UITestSchedule, item["id"])
    stored_schedule.next_run_at = utc_now()
    db_session.commit()
    from app.services.ui_test_service import enqueue_due_schedules
    assert enqueue_due_schedules(db_session) == 1
    scheduled_task = db_session.query(UITestExecutionTask).filter(UITestExecutionTask.schedule_id == item["id"], UITestExecutionTask.status == "queued").one()
    assert scheduled_task.script_version_id == version_id
    assert scheduled_task.runner_config["environment_revision"] == environment["revision"]
    assert scheduled_task.runner_config["timeout_seconds"] == 120
    assert scheduled_task.runner_config["retries"] == 1
    assert scheduled_task.runner_config["execution_mode"] == "standard"

    listed = authorized_client.get("/ui-test/schedules")
    assert listed.status_code == 200, listed.text
    listed_item = next(value for value in listed.json()["data"]["items"] if value["id"] == item["id"])
    assert listed_item["scenario_id"] is None
    assert listed_item["script_version_id"] == version_id

    updated = authorized_client.patch(
        f"/ui-test/schedules/{item['id']}",
        json={"name": "Every five minutes", "schedule": "@every 600", "timezone": "UTC", "enabled": False},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["interval_seconds"] == 600
    assert updated.json()["data"]["next_run_at"] is None

    re_enabled = authorized_client.patch(f"/ui-test/schedules/{item['id']}", json={"enabled": True})
    assert re_enabled.status_code == 200, re_enabled.text
    archived = authorized_client.delete(f"/ui-test/script-assets/{asset_id}")
    assert archived.status_code == 200, archived.text
    stored_schedule = db_session.get(UITestSchedule, item["id"])
    assert stored_schedule.enabled is False
    assert stored_schedule.next_run_at is None


def test_validation_errors_do_not_echo_environment_secrets(authorized_client):
    secret = "sensitive-value-" * 1000
    response = authorized_client.post(
        "/ui-test/environments",
        json={"name": "Too large", "secrets": {"TOKEN_VALUE": secret}, "allowed_hosts": ["example.com"]},
    )
    assert response.status_code == 422
    assert secret not in response.text
    assert all("input" not in error for error in response.json()["detail"])
