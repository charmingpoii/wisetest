def test_list_users(authorized_client):
    resp = authorized_client.get("/users")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "total" in data["data"]
    assert "items" in data["data"]


def test_create_user(authorized_client):
    payload = {
        "username": "newuser",
        "password": "newpass123",
        "email": "newuser@example.com",
        "full_name": "New User",
    }
    resp = authorized_client.post("/users", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["username"] == "newuser"


def test_create_duplicate_user(authorized_client):
    payload = {
        "username": "dupuser",
        "password": "newpass123",
        "email": "dup@example.com",
    }
    resp = authorized_client.post("/users", json=payload)
    assert resp.status_code == 200

    resp = authorized_client.post("/users", json=payload)
    assert resp.status_code == 400


def test_get_user(authorized_client):
    # user id 1 should be the seeded admin
    resp = authorized_client.get("/users/1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["id"] == 1


def test_update_user(authorized_client):
    resp = authorized_client.put("/users/1", json={"full_name": "Updated Admin"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["full_name"] == "Updated Admin"


def test_delete_user(authorized_client):
    # create a user to delete
    resp = authorized_client.post(
        "/users",
        json={"username": "todelete", "password": "pass123", "email": "td@example.com"},
    )
    assert resp.status_code == 200
    user_id = resp.json()["data"]["id"]

    resp = authorized_client.delete(f"/users/{user_id}")
    assert resp.status_code == 200

    resp = authorized_client.get(f"/users/{user_id}")
    assert resp.status_code == 404


def test_cannot_delete_self(authorized_client):
    # current user is admin (id 1)
    resp = authorized_client.delete("/users/1")
    assert resp.status_code == 400
