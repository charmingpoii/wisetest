from app.db.models import Role, RolePermission, Permission, User, UITestExecutionTask
from app.core.security import get_password_hash


def test_ui_only_user_sees_execution_menu_and_only_own_runs(client, db_session):
    role = Role(name="ui-only-navigation", is_system=False)
    db_session.add(role)
    db_session.flush()
    permission = db_session.query(Permission).filter_by(code="ui_test:view").one()
    db_session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    user = User(username="ui-navigation", hashed_password=get_password_hash("test-password"), role_id=role.id, is_active=True)
    db_session.add(user)
    db_session.flush()
    admin = db_session.query(User).filter_by(username="admin").one()
    db_session.add_all([
        UITestExecutionTask(name="own-run", created_by=user.id, status="passed"),
        UITestExecutionTask(name="other-run", created_by=admin.id, status="failed"),
    ])
    db_session.commit()
    token = client.post("/auth/login", json={"username": user.username, "password": "test-password"}).json()["data"]["token"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    menus = client.get("/auth/menus", headers=headers).json()["data"]
    automation = next(m for m in menus if m["path"] == "/auto-test")
    assert {m["path"] for m in automation["children"]} == {"/auto-test/ui", "/auto-test/executions"}
    response = client.get("/ui-test/execution-tasks", headers=headers)
    assert response.status_code == 200, response.text
    assert [t["name"] for t in response.json()["data"]["items"]] == ["own-run"]
    assert client.get("/auto-test/projects/executions", headers=headers).status_code == 403


def test_execution_lists_empty_and_authenticated(authorized_client):
    for path in ("/ui-test/execution-tasks", "/auto-test/projects/executions"):
        response = authorized_client.get(path)
        assert response.status_code == 200, response.text
        assert response.json()["data"] == {"total": 0, "items": []}


def test_navigation_has_five_independent_destinations(authorized_client):
    menus = authorized_client.get("/auth/menus").json()["data"]
    automation = next(m for m in menus if m["path"] == "/auto-test")
    assert [m["path"] for m in automation["children"]] == [
        "/auto-test/projects", "/auto-test/ui", "/auto-test/load", "/auto-test/executions", "/auto-test/environments",
    ]
