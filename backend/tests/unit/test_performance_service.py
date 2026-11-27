import json
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.services.performance_service import LoadParameters, targets, build_load_script, run_load
from app.services.automation_mcp import MCPError


@pytest.mark.parametrize("values", [{"vus": 11}, {"vus": 3, "iterations": 2}, {"iterations": 1001}, {"p95_ms": 0}, {"script": "attack"}, {"url": "https://example.test"}])
def test_rejects_unbounded_or_executable_input(values):
    with pytest.raises(ValidationError):
        LoadParameters(**values)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://user:secret@example.test/", "https://example.test/?token=secret", "https://example.test/#secret"])
def test_target_configuration_rejects_credentials_and_non_http(monkeypatch, url):
    monkeypatch.setattr(settings, "AUTOMATION_K6_TARGETS", json.dumps([{"id": "target", "name": "test", "url": url}]))
    with pytest.raises(ValueError):
        targets()


def test_load_script_uses_fixed_json_encoded_url(monkeypatch):
    monkeypatch.setattr(settings, "AUTOMATION_K6_TARGETS", "")
    script = build_load_script(LoadParameters(), targets()[0])
    assert '"url": "http://automation-health-target:8000/health"' in script
    assert "maxRedirects: 0" in script
    assert "maxDuration: '30s'" in script


@pytest.mark.parametrize("metrics,passed", [
    ({"requests": 20, "completed_iterations": 20, "p95_ms": 15, "error_rate": 0}, True),
    ({"requests": 20, "completed_iterations": 20, "p95_ms": 2000, "error_rate": 0}, False),
    ({"requests": 20, "completed_iterations": 20, "p95_ms": 15, "error_rate": .1}, False),
    ({"requests": 19, "completed_iterations": 19, "p95_ms": 15, "error_rate": 0}, False),
])
def test_result_verifies_thresholds_and_complete_request_count(monkeypatch, metrics, passed):
    monkeypatch.setattr(settings, "AUTOMATION_K6_TARGETS", "")
    mcp = MagicMock()
    mcp._call.return_value = {"success": True, "stdout": "CC_TEST_K6_SUMMARY=" + json.dumps(metrics)}
    assert run_load(mcp, LoadParameters(), targets()[0])["passed"] is passed


def test_missing_metrics_do_not_pass(monkeypatch):
    monkeypatch.setattr(settings, "AUTOMATION_K6_TARGETS", "")
    mcp = MagicMock()
    mcp._call.return_value = {"success": True, "stdout": "no metrics"}
    with pytest.raises(MCPError):
        run_load(mcp, LoadParameters(), targets()[0])


def test_load_endpoint_persists_history_and_rejects_unknown_target(authorized_client, monkeypatch):
    monkeypatch.setattr(settings, "AUTOMATION_K6_ENABLED", True)
    monkeypatch.setattr(settings, "AUTOMATION_K6_TARGETS", "")
    assert authorized_client.post('/automation-mcp/k6/load-check', json={"target_id": "https://bad.test"}).status_code == 400
    assert authorized_client.post('/automation-mcp/k6/load-check', json={"vus": 11}).status_code == 422
    monkeypatch.setattr('app.api.automation_mcp.AutomationMCP.initialize', lambda self: None)
    monkeypatch.setattr('app.api.automation_mcp.AutomationMCP._call', lambda *args: {"success": True, "stdout": 'CC_TEST_K6_SUMMARY={"requests":20,"completed_iterations":20,"p95_ms":5,"error_rate":0}'})
    response = authorized_client.post('/automation-mcp/k6/load-check', json={})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["passed"]
    history = authorized_client.get('/automation-mcp/k6/runs').json()["data"]["items"]
    assert len(history) == 1
    assert history[0]["metrics"]["requests"] == 20
    assert history[0]["created_at"].endswith(("Z", "+00:00"))
