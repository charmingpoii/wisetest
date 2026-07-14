def test_infra_loads(client):
    """Smoke test: fixtures and app import work."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
