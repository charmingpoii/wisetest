import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_ui_scenario_credentials_are_encrypted_and_never_returned(authorized_client, db_session):
    from app.db.models import UITestScenario
    from app.services.ui_test_service import decrypt_scenario_credentials

    response = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "credential login",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify the authenticated home page",
            "auth_username": "alice@example.com",
            "auth_password": "correct horse battery staple",
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["has_credentials"] is True
    assert "auth_username" not in data
    assert "auth_password" not in data
    assert "auth_reference" not in data

    scenario = db_session.query(UITestScenario).filter_by(id=data["id"]).one()
    assert scenario.auth_credentials_encrypted
    assert "alice@example.com" not in scenario.auth_credentials_encrypted
    assert "correct horse battery staple" not in scenario.auth_credentials_encrypted
    assert decrypt_scenario_credentials(scenario) == {
        "username": "alice@example.com",
        "password": "correct horse battery staple",
    }
    assert "correct horse battery staple" not in authorized_client.get("/ui-test/scenarios").text


def test_ui_scenario_credentials_can_be_reencrypted_during_secret_rotation(authorized_client, db_session, monkeypatch):
    from app.core.config import settings
    from app.db.models import UITestScenario
    from app.services.ui_test_service import decrypt_scenario_credentials, rotate_scenario_credentials

    scenario_data = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "credential rotation",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify credentials survive key rotation",
            "auth_username": "rotation-user",
            "auth_password": "rotation-password",
        },
    ).json()["data"]
    scenario = db_session.query(UITestScenario).filter_by(id=scenario_data["id"]).one()
    old_secret = settings.SECRET_KEY
    old_token = scenario.auth_credentials_encrypted
    new_secret = "new-production-secret-with-at-least-32-bytes"

    assert rotate_scenario_credentials(db_session, old_secret=old_secret, new_secret=new_secret) == 1
    db_session.refresh(scenario)
    assert scenario.auth_credentials_encrypted != old_token

    monkeypatch.setattr(settings, "SECRET_KEY", new_secret)
    assert decrypt_scenario_credentials(scenario) == {
        "username": "rotation-user",
        "password": "rotation-password",
    }


@pytest.mark.parametrize(
    "credentials",
    [
        {"auth_username": "alice"},
        {"auth_password": "secret"},
    ],
)
def test_ui_scenario_requires_complete_credentials(authorized_client, credentials):
    response = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "invalid credentials",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify login",
            **credentials,
        },
    )

    assert response.status_code == 422


def test_ui_scenario_metadata_update_retains_credentials_and_approval(authorized_client, db_session):
    from app.db.models import UITestScenario
    from app.services.ui_test_service import decrypt_scenario_credentials

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "checkout",
            "url": "http://localhost:3000",
            "scenario_description": "Click checkout",
            "auth_username": "alice",
            "auth_password": "secret-password",
            "recipients": ["old@example.com"],
        },
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    version = detail["cases"][0]["versions"][0]
    authorized_client.post(
        f"/ui-test/cases/{detail['cases'][0]['id']}/versions/{version['id']}/approve",
        json={"decision": "approved"},
    )

    response = authorized_client.patch(
        f"/ui-test/scenarios/{scenario['id']}",
        json={"name": "checkout regression", "recipients": ["qa@example.com"]},
    )

    assert response.status_code == 200, response.text
    updated = response.json()["data"]
    assert updated["name"] == "checkout regression"
    assert updated["recipients"] == ["qa@example.com"]
    assert updated["status"] == "approved"
    assert updated["revision"] == 1
    assert updated["has_credentials"] is True
    assert "secret-password" not in response.text
    stored = db_session.query(UITestScenario).filter_by(id=scenario["id"]).one()
    assert decrypt_scenario_credentials(stored) == {"username": "alice", "password": "secret-password"}


def test_ui_scenario_behavior_update_creates_revision_and_stales_old_versions(authorized_client, db_session):
    from app.db.models import UITestSchedule

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "revisioned checkout",
            "url": "http://localhost:3000/v1",
            "scenario_description": "Click checkout",
        },
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    old_case = detail["cases"][0]
    old_version = old_case["versions"][0]
    authorized_client.post(
        f"/ui-test/cases/{old_case['id']}/versions/{old_version['id']}/approve",
        json={"decision": "approved"},
    )
    schedule = UITestSchedule(
        scenario_id=scenario["id"],
        name="stale schedule",
        case_version_ids=[old_version["id"]],
        schedule="@every 3600",
        interval_seconds=3600,
        recipients=[],
        enabled=True,
    )
    db_session.add(schedule)
    db_session.commit()

    response = authorized_client.patch(
        f"/ui-test/scenarios/{scenario['id']}",
        json={"url": "http://localhost:3000/v2", "scenario_description": "Complete checkout"},
    )

    assert response.status_code == 200, response.text
    updated = response.json()["data"]
    assert updated["url"] == "http://localhost:3000/v2"
    assert updated["scenario_description"] == "Complete checkout"
    assert updated["revision"] == 2
    assert updated["status"] == "draft"
    assert updated["cases"][0]["scenario_revision"] == 1
    db_session.refresh(schedule)
    assert schedule.enabled is False
    stale_enable = authorized_client.patch(f"/ui-test/schedules/{schedule.id}", json={"enabled": True})
    assert stale_enable.status_code == 400
    assert "current revision" in stale_enable.text
    stale_approval = authorized_client.post(
        f"/ui-test/cases/{old_case['id']}/versions/{old_version['id']}/approve",
        json={"decision": "approved"},
    )
    assert stale_approval.status_code == 400
    assert "current scenario revision" in stale_approval.text
    stale_execution = authorized_client.post(
        "/ui-test/execution-tasks",
        json={
            "scenario_id": scenario["id"],
            "name": "stale execution",
            "case_version_ids": [old_version["id"]],
            "notify": False,
        },
    )
    assert stale_execution.status_code == 400
    assert "current revision" in stale_execution.text

    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    regenerated = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    assert regenerated["revision"] == 2
    assert sorted(item["scenario_revision"] for item in regenerated["cases"]) == [1, 2]


def test_ui_draft_version_can_be_edited_online_as_new_review_version(authorized_client):
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "editable draft",
            "url": "http://localhost:3000",
            "scenario_description": "Click checkout",
        },
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    case = detail["cases"][0]
    original = case["versions"][0]
    manifest = {
        "schema_version": "1",
        "title": "Edited checkout",
        "url": "http://localhost:3001",
        "steps": [
            {"action": "goto", "url": "http://localhost:3001"},
            {"action": "click", "text": "Search"},
            {"action": "fill", "role": "textbox", "name": "Search", "value": "0513"},
            {"action": "assert_visible", "text": "Result"},
        ],
        "checkpoints": [{"name": "final-state", "step_index": 3, "assertion_type": "screenshot", "target": {"text": "Result"}}],
        "execution": {"browser": "chromium", "viewport": {"width": 1440, "height": 900}},
    }

    response = authorized_client.patch(
        f"/ui-test/cases/{case['id']}/versions/{original['id']}",
        json={"manifest": manifest},
    )

    assert response.status_code == 200, response.text
    edited = response.json()["data"]
    assert edited["id"] != original["id"]
    assert edited["version_number"] == 2
    assert edited["status"] == "review_pending"
    assert edited["manifest"]["url"] == "http://localhost:3001"
    assert "http://localhost:3001" in edited["source_code"]
    refreshed = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    assert refreshed["cases"][0]["title"] == "Edited checkout"
    assert refreshed["cases"][0]["approved_version_id"] is None


def test_ui_approved_version_cannot_be_edited_in_place(authorized_client):
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "protected draft", "url": "http://localhost:3000", "scenario_description": "Click checkout"},
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    case = detail["cases"][0]
    version = case["versions"][0]
    authorized_client.post(f"/ui-test/cases/{case['id']}/versions/{version['id']}/approve", json={"decision": "approved"})
    response = authorized_client.patch(
        f"/ui-test/cases/{case['id']}/versions/{version['id']}",
        json={"manifest": version["manifest"]},
    )
    assert response.status_code == 400
    assert "Approved UI test versions" in response.text


def test_ui_scenario_credentials_can_be_replaced(authorized_client, db_session):
    from app.db.models import UITestScenario
    from app.services.ui_test_service import decrypt_scenario_credentials

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "credential update",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify login",
            "auth_username": "old-user",
            "auth_password": "old-password",
        },
    ).json()["data"]

    response = authorized_client.patch(
        f"/ui-test/scenarios/{scenario['id']}",
        json={"auth_username": "new-user", "auth_password": "new-password"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["has_credentials"] is True
    assert "new-password" not in response.text
    stored = db_session.query(UITestScenario).filter_by(id=scenario["id"]).one()
    assert decrypt_scenario_credentials(stored) == {"username": "new-user", "password": "new-password"}


def test_ui_scenario_credentials_can_be_cleared(authorized_client, db_session):
    from app.db.models import UITestScenario
    from app.services.ui_test_service import decrypt_scenario_credentials

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "credential clear",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify login",
            "auth_username": "old-user",
            "auth_password": "old-password",
        },
    ).json()["data"]

    response = authorized_client.patch(
        f"/ui-test/scenarios/{scenario['id']}",
        json={"clear_credentials": True},
    )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["has_credentials"] is False
    stored = db_session.query(UITestScenario).filter_by(id=scenario["id"]).one()
    assert stored.auth_credentials_encrypted is None
    assert decrypt_scenario_credentials(stored) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"auth_username": "user-only"},
        {"auth_password": "password-only"},
        {"auth_username": None, "auth_password": None},
        {"auth_username": "new-user", "auth_password": "new-password", "clear_credentials": True},
    ],
)
def test_ui_scenario_update_rejects_ambiguous_credentials(authorized_client, payload):
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "credential validation",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify login",
        },
    ).json()["data"]

    response = authorized_client.patch(f"/ui-test/scenarios/{scenario['id']}", json=payload)

    assert response.status_code == 422


@pytest.mark.parametrize("field", ["name", "url", "scenario_description", "recipients"])
def test_ui_scenario_update_rejects_explicit_nulls(authorized_client, field):
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "null validation", "url": "http://localhost:3000", "scenario_description": "Verify home"},
    ).json()["data"]

    response = authorized_client.patch(f"/ui-test/scenarios/{scenario['id']}", json={field: None})

    assert response.status_code == 422


def test_ui_scenario_archive_hides_it_and_disables_schedules(authorized_client, db_session):
    from app.db.models import UITestScenario, UITestSchedule

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "archive scenario",
            "url": "http://localhost:3000",
            "scenario_description": "Verify home",
        },
    ).json()["data"]
    schedule = UITestSchedule(
        scenario_id=scenario["id"],
        name="legacy schedule",
        case_version_ids=[],
        schedule="@every 3600",
        interval_seconds=3600,
        enabled=True,
    )
    db_session.add(schedule)
    db_session.commit()

    response = authorized_client.delete(f"/ui-test/scenarios/{scenario['id']}")

    assert response.status_code == 200, response.text
    archived = response.json()["data"]
    assert archived["status"] == "archived"
    assert archived["archived_at"] is not None
    stored = db_session.query(UITestScenario).filter_by(id=scenario["id"]).one()
    db_session.refresh(schedule)
    assert stored.archived_by is not None
    assert schedule.enabled is False
    assert schedule.next_run_at is None
    visible = authorized_client.get("/ui-test/scenarios").json()["data"]
    assert visible["total"] == 0
    history = authorized_client.get("/ui-test/scenarios?include_archived=true").json()["data"]
    assert history["total"] == 1
    assert history["items"][0]["id"] == scenario["id"]
    assert authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").status_code == 200
    rejected_update = authorized_client.patch(
        f"/ui-test/scenarios/{scenario['id']}",
        json={"name": "should not change"},
    )
    assert rejected_update.status_code == 400
    rejected_generation = authorized_client.post(
        f"/ui-test/scenarios/{scenario['id']}/generations",
        json={"generator": "builtin"},
    )
    assert rejected_generation.status_code == 400


def test_agent_generation_uses_ephemeral_credential_file(authorized_client, monkeypatch):
    from app.services import ui_test_service

    observed = {}

    def fake_run(_command, **kwargs):
        credential_path = Path(kwargs["env"]["UI_TEST_CREDENTIAL_FILE"])
        observed["path"] = credential_path
        observed["credentials"] = json.loads(credential_path.read_text(encoding="utf-8"))
        exploration_input = Path(kwargs["env"]["UI_TEST_EXPLORATION_INPUT"]).read_text(encoding="utf-8")
        assert "alice-login" not in exploration_input
        assert "login-password" not in exploration_input
        assert json.loads(exploration_input)["has_credentials"] is True
        Path(kwargs["env"]["UI_TEST_EXPLORATION_OUTPUT"]).write_text(
            json.dumps(
                {
                    "evidence": {"agent": "codex", "event_count": 2, "mcp_tool_calls": 1, "mcp_tool_errors": 0},
                    "cases": [
                        {
                            "title": "Authenticated home",
                            "description": "Verify the authenticated home page",
                            "steps": [{"action": "assert_visible", "role": "heading", "name": "Home"}],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(ui_test_service.subprocess, "run", fake_run)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "authenticated generation",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify home",
            "auth_username": "alice-login",
            "auth_password": "login-password",
        },
    ).json()["data"]
    response = authorized_client.post(
        f"/ui-test/scenarios/{scenario['id']}/generations",
        json={"generator": "openai_compatible"},
    )

    assert response.status_code == 200, response.text
    assert observed["credentials"] == {"username": "alice-login", "password": "login-password"}
    assert not observed["path"].exists()


def test_execution_uses_ephemeral_credential_file(authorized_client, monkeypatch):
    from app.core.config import settings
    from app.services import ui_test_service

    observed = {}

    def fake_run(_command, **kwargs):
        credential_path = Path(kwargs["env"]["UI_TEST_CREDENTIAL_FILE"])
        observed["path"] = credential_path
        observed["credentials"] = json.loads(credential_path.read_text(encoding="utf-8"))
        Path(kwargs["env"]["UI_TEST_OUTPUT_FILE"]).write_text(
            json.dumps({"status": "passed", "checkpoints": [], "artifacts": [], "healing": []}),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(settings, "UI_TEST_RUNNER_COMMAND", "fake-ui-runner")
    monkeypatch.setattr(ui_test_service.subprocess, "run", fake_run)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "authenticated execution",
            "url": "http://localhost:3000/login",
            "scenario_description": "Verify home",
            "auth_username": "execution-user",
            "auth_password": "execution-password",
        },
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    case = detail["cases"][0]
    version = case["versions"][0]
    authorized_client.post(
        f"/ui-test/cases/{case['id']}/versions/{version['id']}/approve",
        json={"decision": "approved"},
    )

    response = authorized_client.post(
        "/ui-test/execution-tasks",
        json={
            "scenario_id": scenario["id"],
            "name": "credential execution",
            "case_version_ids": [version["id"]],
            "notify": False,
        },
    )

    assert response.status_code == 200, response.text
    assert observed["credentials"] == {"username": "execution-user", "password": "execution-password"}
    assert not observed["path"].exists()


def test_ui_scenario_generates_and_approves_cases(authorized_client):
    response = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "登录场景",
            "url": "http://localhost:3000/login",
            "scenario_description": "点击登录按钮。输入用户名为 alice。验证进入首页。",
            "recipients": ["qa@example.com"],
        },
    )
    assert response.status_code == 200, response.text
    scenario = response.json()["data"]
    assert scenario["status"] == "draft"

    response = authorized_client.post(
        f"/ui-test/scenarios/{scenario['id']}/generations",
        json={"generator": "builtin"},
    )
    assert response.status_code == 200, response.text

    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}")
    assert detail.status_code == 200, detail.text
    cases = detail.json()["data"]["cases"]
    assert cases
    version = cases[0]["versions"][0]
    assert version["status"] == "review_pending"
    assert version["manifest"]["steps"][0]["action"] == "goto"

    response = authorized_client.post(
        f"/ui-test/cases/{cases[0]['id']}/versions/{version['id']}/approve",
        json={"decision": "approved"},
    )
    assert response.status_code == 200, response.text

    refreshed = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    approved_version = refreshed["cases"][0]["versions"][0]
    assert refreshed["cases"][0]["approved_version_id"] == approved_version["id"]


def test_agent_generation_uses_explorer_output_and_rejects_unsafe_actions(authorized_client, monkeypatch):
    from app.services import ui_test_service

    safe_output = {
        "evidence": {"agent": "codex", "event_count": 8, "mcp_tool_calls": 3, "mcp_tool_errors": 0},
        "cases": [
            {
                "title": "Open account menu",
                "description": "Open the account menu and verify it is visible",
                "steps": [
                    {"action": "fill", "role": "textbox", "name": "Search", "value": "profile"},
                    {"action": "click", "role": "button", "name": "Account"},
                    {"action": "assert_visible", "role": "menu", "name": "Account"},
                ],
            }
        ]
    }

    def explorer_result(payload):
        def fake_run(_command, **kwargs):
            Path(kwargs["env"]["UI_TEST_EXPLORATION_OUTPUT"]).write_text(json.dumps(payload), encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        return fake_run

    monkeypatch.setattr(ui_test_service.subprocess, "run", explorer_result(safe_output))
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "agent draft", "url": "http://localhost:3000", "scenario_description": "Open account settings"},
    ).json()["data"]
    generated = authorized_client.post(
        f"/ui-test/scenarios/{scenario['id']}/generations",
        json={"generator": "openai_compatible"},
    )
    assert generated.status_code == 200, generated.text
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    steps = detail["cases"][0]["versions"][0]["manifest"]["steps"]
    evidence = detail["cases"][0]["versions"][0]["validation_results"]["exploration_evidence"]
    assert steps[0] == {"action": "goto", "url": "http://localhost:3000"}
    assert steps[1] == {"action": "fill", "role": "textbox", "name": "Search", "value": "profile"}
    assert steps[2] == {"action": "click", "role": "button", "name": "Account"}
    assert steps[3] == {"action": "assert_visible", "role": "menu", "name": "Account"}
    assert evidence == {"agent": "codex", "event_count": 8, "mcp_tool_calls": 3, "mcp_tool_errors": 0}

    unsafe_output = {
        "cases": [
            {"title": "unsafe", "description": "unsafe", "steps": [{"action": "shell", "command": "whoami"}]}
        ]
    }
    monkeypatch.setattr(ui_test_service.subprocess, "run", explorer_result(unsafe_output))
    unsafe = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "unsafe agent draft", "url": "http://localhost:3000", "scenario_description": "Run unsafe action"},
    ).json()["data"]
    with pytest.raises(ValueError, match="unsupported UI test action"):
        authorized_client.post(
            f"/ui-test/scenarios/{unsafe['id']}/generations",
            json={"generator": "openai_compatible"},
        )
    failed = authorized_client.get(f"/ui-test/scenarios/{unsafe['id']}").json()["data"]
    assert failed["status"] == "generation_failed"
    assert failed["cases"] == []


def test_agent_generation_accepts_an_observed_role_without_an_accessible_name(authorized_client, monkeypatch):
    from app.services import ui_test_service

    def fake_run(_command, **kwargs):
        Path(kwargs["env"]["UI_TEST_EXPLORATION_OUTPUT"]).write_text(
            json.dumps(
                {
                    "evidence": {"agent": "codex", "event_count": 8, "mcp_tool_calls": 3, "mcp_tool_errors": 0},
                    "cases": [
                        {
                            "title": "Fill the only search box",
                            "description": "Fill the observed textbox without submitting",
                            "steps": [
                                {"action": "fill", "role": "textbox", "name": None, "value": "lol"},
                                {"action": "assert_visible", "role": "textbox", "name": None},
                            ],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(ui_test_service.subprocess, "run", fake_run)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "role-only search", "url": "http://localhost:3000", "scenario_description": "Fill search"},
    ).json()["data"]

    generated = authorized_client.post(
        f"/ui-test/scenarios/{scenario['id']}/generations",
        json={"generator": "openai_compatible"},
    )

    assert generated.status_code == 200, generated.text
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    assert detail["cases"][0]["versions"][0]["manifest"]["steps"][1:] == [
        {"action": "fill", "role": "textbox", "value": "lol"},
        {"action": "assert_visible", "role": "textbox"},
    ]
    assert detail["cases"][0]["versions"][0]["manifest"]["checkpoints"][0]["max_diff_pixel_ratio"] == 0.01
    assert detail["cases"][0]["versions"][0]["manifest"]["checkpoints"][0]["target"] == {"role": "textbox"}


def test_ui_execution_is_one_task_and_reports_runner_configuration_error(authorized_client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "UI_TEST_RUNNER_COMMAND", None)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "执行场景", "url": "http://localhost:3000", "scenario_description": "验证首页"},
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    case = detail["cases"][0]
    version = case["versions"][0]
    authorized_client.post(f"/ui-test/cases/{case['id']}/versions/{version['id']}/approve", json={"decision": "approved"})
    response = authorized_client.post(
        "/ui-test/execution-tasks",
        json={"scenario_id": scenario["id"], "name": "nightly", "case_version_ids": [version["id"]], "notify": True},
    )
    assert response.status_code == 200, response.text
    task = authorized_client.get(f"/ui-test/execution-tasks/{response.json()['data']['id']}")
    assert task.status_code == 200, task.text
    data = task.json()["data"]
    assert data["status"] in {"queued", "failed", "infrastructure_error"}
    assert len(data["case_runs"]) == 1
    if data["status"] != "queued":
        report = authorized_client.get(f"/ui-test/execution-tasks/{data['id']}/report")
        assert report.status_code == 200
        assert "UI Test Report" in report.text


def test_ui_schedule_requires_approved_version_and_complete_baseline(authorized_client, db_session):
    from app.db.models import UITestBaseline
    from app.services import ui_test_service

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "计划场景", "url": "http://localhost:3000", "scenario_description": "验证首页"},
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    version = detail["cases"][0]["versions"][0]
    denied = authorized_client.post(
        "/ui-test/schedules",
        json={"scenario_id": scenario["id"], "name": "hourly", "case_version_ids": [version["id"]], "schedule": "@every 3600"},
    )
    assert denied.status_code == 400
    authorized_client.post(f"/ui-test/cases/{detail['cases'][0]['id']}/versions/{version['id']}/approve", json={"decision": "approved"})
    missing_baseline = authorized_client.post(
        "/ui-test/schedules",
        json={"scenario_id": scenario["id"], "name": "hourly", "case_version_ids": [version["id"]], "schedule": "@every 3600"},
    )
    assert missing_baseline.status_code == 400
    artifact = Path(ui_test_service.settings.UPLOAD_DIR) / "ui-tests" / "approved-schedule-baseline.png"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"approved baseline")
    db_session.add(
        UITestBaseline(
            case_version_id=version["id"],
            checkpoint_id=version["checkpoints"][0]["id"],
            artifact_path=artifact.relative_to(Path(ui_test_service.settings.UPLOAD_DIR)).as_posix(),
            status="approved",
        )
    )
    db_session.commit()
    created = authorized_client.post(
        "/ui-test/schedules",
        json={"scenario_id": scenario["id"], "name": "hourly", "case_version_ids": [version["id"]], "schedule": "@every 3600"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["data"]["interval_seconds"] == 3600


def test_ui_schedule_can_be_fully_updated(authorized_client, db_session):
    from app.db.models import UITestSchedule

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "scheduled scenario", "url": "http://localhost:3000", "scenario_description": "Verify home"},
    ).json()["data"]
    schedule = UITestSchedule(
        scenario_id=scenario["id"],
        name="old schedule",
        case_version_ids=[101],
        schedule="@every 3600",
        interval_seconds=3600,
        timezone="Asia/Shanghai",
        recipients=["old@example.com"],
        enabled=True,
    )
    db_session.add(schedule)
    db_session.commit()

    response = authorized_client.patch(
        f"/ui-test/schedules/{schedule.id}",
        json={
            "name": "nightly smoke",
            "schedule": "@every 7200",
            "timezone": "UTC",
            "recipients": ["qa@example.com"],
            "enabled": False,
        },
    )

    assert response.status_code == 200, response.text
    updated = response.json()["data"]
    assert updated["name"] == "nightly smoke"
    assert updated["schedule"] == "@every 7200"
    assert updated["interval_seconds"] == 7200
    assert updated["timezone"] == "UTC"
    assert updated["recipients"] == ["qa@example.com"]
    assert updated["enabled"] is False
    assert updated["next_run_at"] is None


def test_ui_schedule_can_be_archived_and_queried_as_history(authorized_client, db_session):
    from app.db.models import UITestSchedule

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "schedule archive", "url": "http://localhost:3000", "scenario_description": "Verify home"},
    ).json()["data"]
    schedule = UITestSchedule(
        scenario_id=scenario["id"],
        name="retired schedule",
        case_version_ids=[101],
        schedule="@every 3600",
        interval_seconds=3600,
        recipients=[],
        enabled=True,
    )
    db_session.add(schedule)
    db_session.commit()

    response = authorized_client.delete(f"/ui-test/schedules/{schedule.id}")

    assert response.status_code == 200, response.text
    archived = response.json()["data"]
    assert archived["enabled"] is False
    assert archived["archived_at"] is not None
    assert archived["archived_by"] is not None
    assert authorized_client.get("/ui-test/schedules").json()["data"]["total"] == 0
    history = authorized_client.get("/ui-test/schedules?include_archived=true").json()["data"]
    assert history["total"] == 1
    assert history["items"][0]["id"] == schedule.id


def test_ui_schedule_run_now_copies_saved_versions_and_recipients(authorized_client, db_session, monkeypatch):
    from app.api import ui_test as ui_test_api
    from app.db.models import UITestExecutionTask, UITestSchedule

    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "manual schedule", "url": "http://localhost:3000", "scenario_description": "Verify home"},
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    case = detail["cases"][0]
    version = case["versions"][0]
    authorized_client.post(
        f"/ui-test/cases/{case['id']}/versions/{version['id']}/approve",
        json={"decision": "approved"},
    )
    schedule = UITestSchedule(
        scenario_id=scenario["id"],
        name="saved smoke",
        case_version_ids=[version["id"]],
        schedule="@every 3600",
        interval_seconds=3600,
        recipients=["scheduled@example.com"],
        enabled=True,
    )
    db_session.add(schedule)
    db_session.commit()
    monkeypatch.setattr(ui_test_api, "enqueue_job", lambda *_args, **_kwargs: SimpleNamespace(id=9001))

    response = authorized_client.post(f"/ui-test/schedules/{schedule.id}/run")

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["job_id"] == 9001
    assert data["schedule_id"] == schedule.id
    assert data["trigger"] == "manual_schedule"
    assert data["case_version_ids"] == [version["id"]]
    task = db_session.query(UITestExecutionTask).filter_by(id=data["id"]).one()
    assert task.runner_config == {"notify": True, "recipients": ["scheduled@example.com"]}
    assert [run.case_version_id for run in task.case_runs] == [version["id"]]


def test_ui_task_aggregates_cases_sends_one_notification_and_approves_real_baseline(
    authorized_client,
    db_session,
    monkeypatch,
):
    from app.db.models import UITestArtifact, UITestNotificationOutbox
    from app.services import ui_test_service

    def fake_run(_task, case_run, *, root):
        checkpoint = case_run.case_version.checkpoints[0]
        screenshot = root / f"case-{case_run.case_version_id}-{checkpoint.name}.png"
        screenshot.write_bytes(b"real screenshot candidate")
        return {
            "status": "passed",
            "checkpoints": [
                {
                    "name": checkpoint.name,
                    "type": "screenshot",
                    "status": "captured",
                    "path": str(screenshot),
                }
            ],
        }

    monkeypatch.setattr(ui_test_service, "_run_one_case", fake_run)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={
            "name": "checkout journey",
            "url": "http://localhost:3000",
            "scenario_description": "Click login\nClick checkout",
            "recipients": ["qa@example.com"],
        },
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    assert len(detail["cases"]) == 2
    version_ids = []
    for case in detail["cases"]:
        version = case["versions"][0]
        version_ids.append(version["id"])
        approved = authorized_client.post(
            f"/ui-test/cases/{case['id']}/versions/{version['id']}/approve",
            json={"decision": "approved"},
        )
        assert approved.status_code == 200, approved.text

    created = authorized_client.post(
        "/ui-test/execution-tasks",
        json={
            "scenario_id": scenario["id"],
            "name": "checkout regression",
            "case_version_ids": version_ids,
            "notify": True,
        },
    )
    assert created.status_code == 200, created.text
    task = authorized_client.get(f"/ui-test/execution-tasks/{created.json()['data']['id']}").json()["data"]
    assert task["status"] == "baseline_pending"
    assert task["aggregate"]["total"] == 2
    assert len(task["case_runs"]) == 2
    assert task["report_path"] is None
    assert task["case_runs"][0]["result"]["checkpoints"][0]["path"].startswith("/api/ui-test/")
    assert db_session.query(UITestNotificationOutbox).filter_by(task_id=task["id"]).count() == 1
    artifacts = db_session.query(UITestArtifact).filter_by(task_id=task["id"]).all()
    assert len(artifacts) == 4
    assert all(artifact.sha256 and artifact.expires_at for artifact in artifacts)
    ui_test_service.execute_task(db_session, task["id"])
    assert db_session.query(UITestNotificationOutbox).filter_by(task_id=task["id"]).count() == 1
    assert all(run.attempts == 1 for run in db_session.query(ui_test_service.UITestCaseRun).filter_by(task_id=task["id"]).all())

    first_case = detail["cases"][0]
    first_version = first_case["versions"][0]
    checkpoint_id = first_version["checkpoints"][0]["id"]
    empty_approval = authorized_client.post(
        f"/ui-test/cases/{first_case['id']}/versions/{first_version['id']}/baselines/{checkpoint_id}/approve",
        json={"decision": "approved"},
    )
    assert empty_approval.status_code == 400

    case_run = next(run for run in task["case_runs"] if run["case_version_id"] == first_version["id"])
    baseline = authorized_client.post(
        f"/ui-test/execution-tasks/{task['id']}/case-runs/{case_run['id']}/baselines/{checkpoint_id}/approve"
    )
    assert baseline.status_code == 200, baseline.text
    assert baseline.json()["data"]["artifact_path"].startswith("ui-tests/")
    assert len(baseline.json()["data"]["sha256"]) == 64

    sent_messages = []

    class FakeSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self):
            pass

        def login(self, *_args):
            pass

        def send_message(self, email):
            sent_messages.append(email)

    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_SMTP_FROM", "ui-tests@example.com")
    monkeypatch.setattr(ui_test_service.smtplib, "SMTP", FakeSMTP)
    ui_test_service.send_notification(db_session, task["id"])
    ui_test_service.send_notification(db_session, task["id"])
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "qa@example.com"
    assert any(part.get_filename() == f"ui-test-task-{task['id']}.html" for part in sent_messages[0].iter_attachments())
    html_body = sent_messages[0].get_body(preferencelist=("html",))
    assert html_body is not None
    assert "cid:ui-test-screenshot-" in html_body.get_content()
    inline_images = [
        part
        for part in sent_messages[0].walk()
        if part.get_content_maintype() == "image" and part.get_content_disposition() == "inline"
    ]
    assert inline_images
    assert inline_images[0]["Content-ID"].startswith("<ui-test-screenshot-")


def test_scheduled_task_completes_all_cases_and_sends_one_aggregate_email(authorized_client, db_session, monkeypatch):
    from datetime import timedelta

    from app.core.time import utc_now
    from app.db.models import UITestBaseline, UITestNotificationOutbox, UITestSchedule
    from app.services import ui_test_service

    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_PUBLIC_BASE_URL", "http://localhost:8000")

    def fake_run(_task, case_run, *, root):
        checkpoint = case_run.case_version.checkpoints[0]
        screenshot = root / f"scheduled-{case_run.case_version_id}.png"
        screenshot.write_bytes(b"scheduled screenshot")
        return {"status": "passed", "checkpoints": [{"name": checkpoint.name, "type": "screenshot", "status": "matched", "path": str(screenshot)}]}

    monkeypatch.setattr(ui_test_service, "_run_one_case", fake_run)
    scenario = authorized_client.post(
        "/ui-test/scenarios",
        json={"name": "scheduled checkout", "url": "http://localhost:3000", "scenario_description": "Click login\nClick checkout", "recipients": ["schedule@example.com"]},
    ).json()["data"]
    authorized_client.post(f"/ui-test/scenarios/{scenario['id']}/generations", json={"generator": "builtin"})
    detail = authorized_client.get(f"/ui-test/scenarios/{scenario['id']}").json()["data"]
    version_ids = []
    for item in detail["cases"]:
        version = item["versions"][0]
        version_ids.append(version["id"])
        authorized_client.post(f"/ui-test/cases/{item['id']}/versions/{version['id']}/approve", json={"decision": "approved"})
        baseline_path = Path(ui_test_service.settings.UPLOAD_DIR) / "ui-tests" / "scheduled-baselines" / f"{version['id']}.png"
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_bytes(b"baseline")
        db_session.add(UITestBaseline(
            case_version_id=version["id"],
            checkpoint_id=version["checkpoints"][0]["id"],
            artifact_path=baseline_path.relative_to(Path(ui_test_service.settings.UPLOAD_DIR)).as_posix(),
            status="approved",
        ))
    db_session.commit()
    created = authorized_client.post(
        "/ui-test/schedules",
        json={"scenario_id": scenario["id"], "name": "scheduled checkout", "case_version_ids": version_ids, "schedule": "@every 3600", "recipients": ["schedule@example.com"]},
    )
    assert created.status_code == 200, created.text
    schedule = db_session.query(UITestSchedule).filter(UITestSchedule.id == created.json()["data"]["id"]).one()
    schedule.next_run_at = utc_now() - timedelta(seconds=1)
    db_session.commit()

    assert ui_test_service.enqueue_due_schedules(db_session) == 1
    task = db_session.query(ui_test_service.UITestExecutionTask).filter_by(schedule_id=schedule.id).one()
    assert task.trigger == "schedule"
    assert task.runner_config["recipients"] == ["schedule@example.com"]
    ui_test_service.execute_task(db_session, task.id)
    assert task.status == "passed"
    assert db_session.query(UITestNotificationOutbox).filter_by(task_id=task.id).count() == 1
    schedule_view = authorized_client.get("/ui-test/schedules").json()["data"]["items"][0]
    assert schedule_view["last_task"]["id"] == task.id

    sent_messages = []

    class FakeSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self):
            pass

        def login(self, *_args):
            pass

        def send_message(self, email):
            sent_messages.append(email)

    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_SMTP_FROM", "ui-tests@example.com")
    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_SMTP_USERNAME", None)
    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_PUBLIC_BASE_URL", "http://localhost:8000")
    monkeypatch.setattr(ui_test_service.smtplib, "SMTP", FakeSMTP)
    ui_test_service.send_notification(db_session, task.id)
    ui_test_service.send_notification(db_session, task.id)
    assert len(sent_messages) == 1
    assert "免登录报告" in sent_messages[0].get_body(preferencelist=("plain",)).get_content()
    report_attachment = next(part for part in sent_messages[0].iter_attachments() if part.get_filename() == f"ui-test-task-{task.id}.html")
    report_html = report_attachment.get_payload(decode=True).decode("utf-8")
    assert "http://localhost:8000/ui-test/public/execution-tasks/" in report_html
