import json

from app.core.security import get_password_hash
from app.db.models import AuditLog, Permission, Role, RolePermission, TestCaseSkill, User
from app.services.testcase_execution_config import execution_config_from_content


def _create_test_user(db_session, username: str, extra_permissions: tuple[str, ...] = ()) -> None:
    role = Role(name=f"{username}_role", description="Skill visibility test role")
    db_session.add(role)
    db_session.flush()
    permissions = (
        db_session.query(Permission)
        .filter(
            Permission.code.in_(
                ["testcase:view", "testcase:create", "testcase:update", "testcase:delete", *extra_permissions]
            )
        )
        .all()
    )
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


def _login(client, username: str, password: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["data"]["token"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_skill(client, headers: dict[str, str], name: str, visibility: str) -> dict:
    response = client.post(
        "/skills",
        data={
            "name": name,
            "category": "general",
            "content": f"# {name}",
            "visibility": visibility,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_skill_visibility_and_ownership(client, db_session, superadmin_token):
    _create_test_user(db_session, "skill_user")
    admin_headers = {"Authorization": f"Bearer {superadmin_token}"}
    user_headers = _login(client, "skill_user", "test-password")

    public_skill = _create_skill(client, admin_headers, "Admin public", "public")
    private_skill = _create_skill(client, admin_headers, "Admin private", "private")
    system_skill = _create_skill(client, admin_headers, "Admin system", "system")
    own_private = _create_skill(client, user_headers, "User private", "private")

    response = client.get("/skills", params={"scope": "all"}, headers=user_headers)
    assert response.status_code == 200
    visible_ids = {item["id"] for item in response.json()["data"]["items"]}
    assert public_skill["id"] in visible_ids
    assert own_private["id"] in visible_ids
    assert private_skill["id"] not in visible_ids
    assert system_skill["id"] in visible_ids

    assert client.get(f"/skills/{private_skill['id']}", headers=user_headers).status_code == 403
    assert client.get(f"/skills/{system_skill['id']}", headers=user_headers).status_code == 200
    assert client.put(
        f"/skills/{system_skill['id']}", data={"name": "Changed"}, headers=user_headers
    ).status_code == 403
    assert client.put(
        f"/skills/{public_skill['id']}", data={"name": "Changed"}, headers=user_headers
    ).status_code == 403
    assert client.post(
        "/skills",
        data={"name": "Denied", "category": "general", "content": "Denied", "visibility": "system"},
        headers=user_headers,
    ).status_code == 403


def test_generation_rejects_inaccessible_skill(client, db_session, superadmin_token):
    _create_test_user(db_session, "generation_user")
    admin_headers = {"Authorization": f"Bearer {superadmin_token}"}
    user_headers = _login(client, "generation_user", "test-password")
    private_skill = _create_skill(client, admin_headers, "Private generation skill", "private")

    response = client.post(
        "/testcases/outlines/create-agentic",
        data={
            "title": "Unauthorized skill",
            "supplement": "Generate a login test",
            "skill_ids": json.dumps([private_skill["id"]]),
        },
        headers=user_headers,
    )
    assert response.status_code == 400
    assert "无权使用" in response.json()["detail"]


def test_builtin_skill_is_read_only_even_for_superadmin(client, db_session, superadmin_token):
    from app.db.models import TestCaseSkill

    builtin = db_session.query(TestCaseSkill).filter(TestCaseSkill.is_system == True).first()
    headers = {"Authorization": f"Bearer {superadmin_token}"}

    detail = client.get(f"/skills/{builtin.id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["is_builtin"] is True

    update = client.put(f"/skills/{builtin.id}", data={"name": "Changed"}, headers=headers)
    assert update.status_code == 403
    delete = client.delete(f"/skills/{builtin.id}", headers=headers)
    assert delete.status_code == 403


def test_system_manager_cannot_modify_another_users_regular_skill(
    client, db_session, superadmin_token
):
    _create_test_user(db_session, "skill_system_manager", ("skill:manage_system",))
    admin_headers = {"Authorization": f"Bearer {superadmin_token}"}
    manager_headers = _login(client, "skill_system_manager", "test-password")
    public_skill = _create_skill(client, admin_headers, "Admin public owned", "public")

    response = client.put(
        f"/skills/{public_skill['id']}", data={"name": "Unauthorized change"}, headers=manager_headers
    )
    assert response.status_code == 403


def test_skill_owner_can_publish_clear_description_and_audit_content(
    client, db_session
):
    _create_test_user(db_session, "skill_owner")
    headers = _login(client, "skill_owner", "test-password")
    create = client.post(
        "/skills",
        data={
            "name": "Editable skill",
            "description": "Remove me",
            "category": "general",
            "content": "# Before",
            "visibility": "private",
        },
        headers=headers,
    )
    skill_id = create.json()["data"]["id"]

    update = client.put(
        f"/skills/{skill_id}",
        data={
            "description": "",
            "content": "# After",
            "visibility": "public",
        },
        headers=headers,
    )
    assert update.status_code == 200, update.text
    updated = update.json()["data"]
    assert updated["visibility"] == "public"
    assert updated["description"] == ""
    assert updated["content"] == "# After"

    db_session.expire_all()
    persisted = db_session.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).one()
    assert persisted.visibility == "public"
    assert persisted.description == ""

    audit = db_session.query(AuditLog).filter(
        AuditLog.resource_type == "skill",
        AuditLog.resource_id == skill_id,
        AuditLog.action == "update",
    ).order_by(AuditLog.id.desc()).first()
    change = audit.detail["content_change"]
    assert change["changed"] is True
    assert change["before"]["bytes"] == len("# Before".encode("utf-8"))
    assert change["after"]["bytes"] == len("# After".encode("utf-8"))
    assert "# Before" not in str(audit.detail)
    assert "# After" not in str(audit.detail)


def test_download_executable_skill_template(client):
    response = client.get("/skills/samples/api")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    config, body = execution_config_from_content(response.text, "skill")
    assert config["category"] == "api"
    assert any(check["check_id"] == "http_contract" for check in config["checks"])
    assert "接口测试技能" in body


def test_download_skill_template_rejects_unknown_category(client):
    response = client.get("/skills/samples/unknown")
    assert response.status_code == 404
