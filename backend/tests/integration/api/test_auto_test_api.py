from datetime import datetime
from unittest.mock import patch


def _fake_report(**kwargs):
    from app.services.auto_test_service import AutoTestReport
    defaults = {
        "id": 1,
        "name": "测试报告",
        "source": "openapi.json",
        "source_path": "http://localhost:8000/openapi.json",
        "status": "completed",
        "total": 10,
        "passed": 10,
        "failed": 0,
        "skipped": 0,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
    }
    defaults.update(kwargs)
    return AutoTestReport(**defaults)


def test_list_auto_test_reports_empty(authorized_client):
    resp = authorized_client.get("/auto-tests")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["total"] == 0


def test_create_auto_test_report_from_openapi(authorized_client):
    with patch("app.api.auto_test.run_auto_test_report") as mock_run:
        mock_run.return_value = _fake_report(name="测试报告")

        resp = authorized_client.post(
            "/auto-tests/from-openapi",
            json={"openapi_url": "http://localhost:8000/openapi.json", "name": "测试报告"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 200
        assert data["data"]["name"] == "测试报告"


def test_get_auto_test_report(authorized_client):
    with patch("app.api.auto_test.run_auto_test_report") as mock_run:
        mock_run.return_value = _fake_report(name="测试报告")

        resp = authorized_client.post(
            "/auto-tests/from-openapi",
            json={"openapi_url": "http://localhost:8000/openapi.json"},
        )
        report_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/auto-tests/{report_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["id"] == report_id


def test_delete_auto_test_report(authorized_client):
    with patch("app.api.auto_test.run_auto_test_report") as mock_run:
        mock_run.return_value = _fake_report(name="待删报告")

        resp = authorized_client.post(
            "/auto-tests/from-openapi",
            json={"openapi_url": "http://localhost:8000/openapi.json", "name": "待删报告"},
        )
        report_id = resp.json()["data"]["id"]

    resp = authorized_client.delete(f"/auto-tests/{report_id}")
    assert resp.status_code == 200

    resp = authorized_client.get(f"/auto-tests/{report_id}")
    assert resp.status_code == 404
