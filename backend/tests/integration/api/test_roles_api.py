def test_list_roles(authorized_client):
    resp = authorized_client.get("/roles")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "items" in data["data"]


def test_create_role(authorized_client):
    payload = {"name": "test_role", "description": "for testing"}
    resp = authorized_client.post("/roles", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["name"] == "test_role"


def test_create_duplicate_role(authorized_client):
    payload = {"name": "dup_role", "description": "for testing"}
    resp = authorized_client.post("/roles", json=payload)
    assert resp.status_code == 200

    resp = authorized_client.post("/roles", json=payload)
    assert resp.status_code == 400


def test_get_role(authorized_client):
    resp = authorized_client.get("/roles/1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200


def test_permissions_list(authorized_client):
    resp = authorized_client.get("/roles/permissions/list")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert isinstance(data["data"], list)


def test_menu_tree(authorized_client):
    resp = authorized_client.get("/roles/menus/tree")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert isinstance(data["data"], list)


def test_create_menu(authorized_client):
    payload = {"name": "测试菜单", "path": "/test/menu", "sort_order": 99}
    resp = authorized_client.post("/roles/menus", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["name"] == "测试菜单"


def test_update_menu(authorized_client):
    # create first
    resp = authorized_client.post("/roles/menus", json={"name": "旧菜单", "path": "/old"})
    menu_id = resp.json()["data"]["id"]

    resp = authorized_client.put(f"/roles/menus/{menu_id}", json={"name": "新菜单", "path": "/new"})
    assert resp.status_code == 200
    assert resp.json()["data"]["name"] == "新菜单"


def test_delete_menu(authorized_client):
    resp = authorized_client.post("/roles/menus", json={"name": "待删菜单", "path": "/del"})
    menu_id = resp.json()["data"]["id"]

    resp = authorized_client.delete(f"/roles/menus/{menu_id}")
    assert resp.status_code == 200

    # deleting again should return 404
    resp = authorized_client.delete(f"/roles/menus/{menu_id}")
    assert resp.status_code == 404


def test_assign_role_permissions(authorized_client):
    # get first permission id
    resp = authorized_client.get("/roles/permissions/list")
    perms = resp.json()["data"]
    assert len(perms) > 0
    perm_id = perms[0]["id"]

    resp = authorized_client.post("/roles/1/permissions", json={"permission_ids": [perm_id]})
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200


def test_assign_role_permissions_with_menu_keys(authorized_client):
    """前端 Tree 组件会把菜单分组 key（如 menu-1）混入选中列表，后端应自动过滤。"""
    resp = authorized_client.get("/roles/permissions/list")
    perms = resp.json()["data"]
    assert len(perms) > 0
    perm_ids = [p["id"] for p in perms[:2]]

    # 混合真实权限 ID 与菜单分组 key
    payload = {"permission_ids": perm_ids + ["menu-1", "menu-3"]}
    resp = authorized_client.post("/roles/1/permissions", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    # 校验返回的权限中不包含菜单 key
    returned_ids = {p["id"] for p in data["data"].get("permissions", [])}
    assert "menu-1" not in returned_ids
    assert "menu-3" not in returned_ids
