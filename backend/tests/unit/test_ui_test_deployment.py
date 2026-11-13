import importlib.util
from pathlib import Path


def test_ui_test_diagnostics_redact_the_configured_project_llm_key(monkeypatch):
    from app.services import ui_test_service

    monkeypatch.setattr(ui_test_service.settings, "LLM_API_KEY", "internal-key-without-sk-prefix")

    assert ui_test_service._redact_diagnostic(
        "provider rejected internal-key-without-sk-prefix"
    ) == "provider rejected [REDACTED]"


def load_deployment_script():
    path = Path(__file__).parents[2] / "scripts" / "check_ui_test_deployment.py"
    spec = importlib.util.spec_from_file_location("check_ui_test_deployment", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_deployment_check_reports_safe_effective_settings(monkeypatch):
    module = load_deployment_script()
    monkeypatch.setattr(module.settings, "SECRET_KEY", "a-real-secret")
    monkeypatch.setattr(module.settings, "APP_ENV", "production")
    monkeypatch.setattr(module.settings, "UI_TEST_PUBLIC_BASE_URL", "https://reports.example.com/api")
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_REQUIRED", False)

    assert module.validate_settings() == []


def test_deployment_check_rejects_localhost_and_incomplete_required_smtp(monkeypatch):
    module = load_deployment_script()
    monkeypatch.setattr(module.settings, "SECRET_KEY", "a-real-secret")
    monkeypatch.setattr(module.settings, "APP_ENV", "production")
    monkeypatch.setattr(module.settings, "UI_TEST_PUBLIC_BASE_URL", "http://localhost:8080/api")
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_REQUIRED", True)
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_USERNAME", None)
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_PASSWORD", None)
    monkeypatch.setattr(module.settings, "UI_TEST_SMTP_FROM", None)

    errors = module.validate_settings()

    assert any("reachable" in error for error in errors)
    assert any("UI_TEST_SMTP_USERNAME" in error for error in errors)
    assert any("UI_TEST_SMTP_PASSWORD" in error for error in errors)
