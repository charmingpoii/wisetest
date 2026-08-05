from pathlib import Path

import pytest

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.models import (
    AuditLog,
    Permission,
    Role,
    RolePermission,
    TestCaseRuleTemplate,
    TestCaseSkill,
    User,
)


def _create_test_user(
    db_session,
    username: str,
    extra_permissions: tuple[str, ...] = (),
) -> None:
    role = Role(name=f"{username}_role", description="Rule template visibility test role")
    db_session.add(role)
    db_session.flush()
    permission_codes = [
        "testcase:view",
        "testcase:create",
        "testcase:update",
        "testcase:delete",
        *extra_permissions,
    ]
    permissions = db_session.query(Permission).filter(Permission.code.in_(permission_codes)).all()
    for permission in permissions:
        db_session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    db_session.add(
        User(
            username=username,
            email=f"{username}@example.com",
            hashed_password=get_password_hash("test-password"),
            role_id=role.id,
            is_active=True,
        )
    )
    db_session.commit()


def _login(client, username: str, password: str = "test-password") -> dict[str, str]:
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["data"]["token"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_system_rule_is_visible_usable_and_read_only_for_regular_user(
    client, db_session
):
    _create_test_user(db_session, "rule_user")
    headers = _login(client, "rule_user")
    builtin = db_session.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.is_builtin == True
    ).one()

    listing = client.get("/rule-templates", params={"scope": "all"}, headers=headers)
    assert listing.status_code == 200
    ids = {item["id"] for item in listing.json()["data"]["items"]}
    assert builtin.id in ids

    detail = client.get(f"/rule-templates/{builtin.id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["is_builtin"] is True

    default = client.post(
        "/rule-templates/set-default",
        json={"template_id": builtin.id},
        headers=headers,
    )
    assert default.status_code == 200

    update = client.put(
        f"/rule-templates/{builtin.id}", data={"name": "Changed"}, headers=headers
    )
    assert update.status_code == 403


def test_rule_can_be_created_from_content_and_rejects_two_content_sources(
    client, db_session, superadmin_token
):
    headers = {"Authorization": f"Bearer {superadmin_token}"}
    response = client.post(
        "/rule-templates",
        data={
            "name": "Online rule",
            "description": "Created in editor",
            "visibility": "private",
            "content": "# Online rule\n\nReturn JSON test cases.",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    created = response.json()["data"]
    assert created["content"] == "# Online rule\n\nReturn JSON test cases."
    assert created["is_builtin"] is False
    assert Path(created["file_path"]).read_text(encoding="utf-8") == created["content"]

    invalid = client.post(
        "/rule-templates",
        data={"name": "Invalid", "visibility": "private", "content": "# Inline"},
        files={"file": ("rule.md", b"# Uploaded", "text/markdown")},
        headers=headers,
    )
    assert invalid.status_code == 400

    empty_update = client.put(
        f"/rule-templates/{created['id']}",
        data={"name": "Should not persist", "content": ""},
        headers=headers,
    )
    assert empty_update.status_code == 400
    unchanged = client.get(f"/rule-templates/{created['id']}", headers=headers).json()["data"]
    assert unchanged["name"] == "Online rule"
    assert unchanged["content"] == created["content"]


def test_rule_online_update_replaces_file_clears_description_and_audits_content(
    client, db_session, superadmin_token
):
    headers = {"Authorization": f"Bearer {superadmin_token}"}
    created_response = client.post(
        "/rule-templates",
        data={
            "name": "Editable rule",
            "description": "Remove me",
            "visibility": "private",
            "content": "# Before\n\nReturn JSON.",
        },
        headers=headers,
    )
    created = created_response.json()["data"]
    old_path = Path(created["file_path"])
    assert old_path.exists()

    update = client.put(
        f"/rule-templates/{created['id']}",
        data={
            "description": "",
            "visibility": "public",
            "content": "# After\n\nReturn JSON arrays.",
        },
        headers=headers,
    )
    assert update.status_code == 200, update.text
    updated = update.json()["data"]
    assert updated["visibility"] == "public"
    assert updated["description"] == ""
    assert updated["content"] == "# After\n\nReturn JSON arrays."
    assert Path(updated["file_path"]).exists()
    assert Path(updated["file_path"]) != old_path
    assert not old_path.exists()

    audit = db_session.query(AuditLog).filter(
        AuditLog.resource_type == "rule_template",
        AuditLog.resource_id == created["id"],
        AuditLog.action == "update",
    ).order_by(AuditLog.id.desc()).first()
    change = audit.detail["content_change"]
    assert change["changed"] is True
    assert change["before"]["bytes"] == len("# Before\n\nReturn JSON.".encode("utf-8"))
    assert change["after"]["bytes"] == len("# After\n\nReturn JSON arrays.".encode("utf-8"))
    assert len(change["before"]["sha256"]) == 64
    assert len(change["after"]["sha256"]) == 64
    assert "# Before" not in str(audit.detail)
    assert "# After" not in str(audit.detail)


def test_rule_online_update_keeps_old_content_when_database_commit_fails(
    client, db_session, superadmin_token, monkeypatch
):
    headers = {"Authorization": f"Bearer {superadmin_token}"}
    created = client.post(
        "/rule-templates",
        data={"name": "Rollback rule", "content": "# Stable\n\nReturn JSON."},
        headers=headers,
    ).json()["data"]
    old_path = Path(created["file_path"])
    files_before = set(Path(settings.UPLOAD_DIR).glob("rule_template_*"))

    def fail_commit():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="database unavailable"):
        client.put(
            f"/rule-templates/{created['id']}",
            data={"content": "# Uncommitted\n\nReturn JSON."},
            headers=headers,
        )

    db_session.expire_all()
    persisted = db_session.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == created["id"]
    ).one()
    assert persisted.content == "# Stable\n\nReturn JSON."
    assert persisted.file_path == str(old_path)
    assert old_path.exists()
    assert set(Path(settings.UPLOAD_DIR).glob("rule_template_*")) == files_before


def test_outline_creation_rejects_another_users_private_rule_and_accepts_system_rule(
    client, db_session, superadmin_token
):
    _create_test_user(db_session, "rule_generation_user")
    admin_headers = {"Authorization": f"Bearer {superadmin_token}"}
    user_headers = _login(client, "rule_generation_user")
    private_rule = client.post(
        "/rule-templates",
        data={"name": "Private generation rule", "content": "# Private\n\nReturn JSON."},
        headers=admin_headers,
    ).json()["data"]
    builtin = db_session.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.is_builtin == True
    ).one()

    denied = client.post(
        "/testcases/outlines/create-agentic",
        data={
            "title": "Denied private rule",
            "supplement": "Generate a login test",
            "rule_template_id": private_rule["id"],
        },
        headers=user_headers,
    )
    assert denied.status_code == 400
    assert "无权使用" in denied.json()["detail"]

    allowed = client.post(
        "/testcases/outlines/create-agentic",
        data={
            "title": "Allowed system rule",
            "supplement": "Generate a login test",
            "rule_template_id": builtin.id,
        },
        headers=user_headers,
    )
    assert allowed.status_code == 200, allowed.text


def test_system_manager_cannot_modify_another_users_regular_rule(
    client, db_session, superadmin_token
):
    _create_test_user(
        db_session,
        "rule_system_manager",
        ("rule_template:manage_system",),
    )
    admin_headers = {"Authorization": f"Bearer {superadmin_token}"}
    manager_headers = _login(client, "rule_system_manager")
    public_rule = client.post(
        "/rule-templates",
        data={
            "name": "Admin public rule",
            "visibility": "public",
            "content": "# Public\n\nReturn JSON.",
        },
        headers=admin_headers,
    ).json()["data"]

    update = client.put(
        f"/rule-templates/{public_rule['id']}",
        data={"name": "Unauthorized"},
        headers=manager_headers,
    )
    assert update.status_code == 403


def test_seed_only_maintains_builtin_resources(client, db_session):
    from app.utils.init_data import _init_system_rule_template, _init_system_skills

    builtin_rule_count = db_session.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.is_builtin == True
    ).count()
    builtin_skill_count = db_session.query(TestCaseSkill).filter(
        TestCaseSkill.is_builtin == True
    ).count()
    custom_rule = TestCaseRuleTemplate(
        name="Custom system rule",
        description="Do not overwrite",
        file_name="custom.md",
        file_path="custom.md",
        file_size=8,
        content="# Custom",
        visibility="system",
        purpose="both",
        is_builtin=False,
        is_active=True,
    )
    custom_skill = TestCaseSkill(
        name="通用测试技能",
        description="Custom copy",
        category="general",
        content="# Custom skill",
        visibility="system",
        purpose="both",
        is_system=True,
        is_builtin=False,
        is_active=True,
    )
    db_session.add_all([custom_rule, custom_skill])
    db_session.commit()

    _init_system_rule_template(db_session)
    _init_system_skills(db_session)
    db_session.refresh(custom_rule)
    db_session.refresh(custom_skill)

    assert custom_rule.content == "# Custom"
    assert custom_skill.content == "# Custom skill"
    assert db_session.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.is_builtin == True
    ).count() == builtin_rule_count
    assert db_session.query(TestCaseSkill).filter(
        TestCaseSkill.is_builtin == True
    ).count() == builtin_skill_count
