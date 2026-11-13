import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_DATABASE_URL, DEFAULT_SECRET_KEY, Settings


def test_blank_cors_origins_falls_back_to_defaults(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "")

    settings = Settings(_env_file=None)

    assert settings.CORS_ORIGINS == [
        "http://localhost:5173",
        "http://localhost:3000",
    ]


def test_shared_dotenv_ignores_compose_only_values(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_PASSWORD=compose-only\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.APP_ENV == "development"


def test_auto_create_db_blank_value_is_treated_as_unset():
    settings = Settings(AUTO_CREATE_DB="", _env_file=None)

    assert settings.AUTO_CREATE_DB is None


def test_auto_test_limits_must_be_positive():
    with pytest.raises(ValidationError, match="AUTO_TEST_AI_BATCH_SIZE"):
        Settings(AUTO_TEST_AI_BATCH_SIZE=0, _env_file=None)


def test_ui_test_deepseek_explorer_has_bounded_tool_rounds():
    settings = Settings(_env_file=None)

    assert settings.UI_TEST_DEEPSEEK_EXPLORER_COMMAND.endswith("deepseek-explore.mjs")
    assert settings.UI_TEST_AGENT_MAX_TOOL_ROUNDS == 30


def test_production_rejects_placeholder_security_values():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY=DEFAULT_SECRET_KEY,
            LLM_API_KEY="sk-real-key",
            DATABASE_URL="postgresql://user:pass@db:5432/app",
            _env_file=None,
        )


def test_production_rejects_default_database_url():
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a-production-secret",
            LLM_API_KEY="sk-real-key",
            DATABASE_URL=DEFAULT_DATABASE_URL,
            _env_file=None,
        )


def test_production_rejects_placeholder_initial_admin_password():
    with pytest.raises(ValidationError, match="INITIAL_ADMIN_PASSWORD"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a-production-secret",
            LLM_API_KEY="sk-real-key",
            DATABASE_URL="postgresql://user:pass@db:5432/app",
            INITIAL_ADMIN_PASSWORD="change-this-before-production",
            _env_file=None,
        )


def test_production_rejects_inline_background_jobs():
    with pytest.raises(ValidationError, match="BACKGROUND_JOBS_INLINE=false"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a-production-secret",
            LLM_API_KEY="sk-real-key",
            DATABASE_URL="postgresql://user:pass@db:5432/app",
            INITIAL_ADMIN_PASSWORD="a-strong-initial-password",
            BACKGROUND_JOBS_INLINE=True,
            _env_file=None,
        )


def test_production_rejects_localhost_public_report_url():
    with pytest.raises(ValidationError, match="UI_TEST_PUBLIC_BASE_URL"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a-production-secret",
            LLM_API_KEY="sk-real-key",
            DATABASE_URL="postgresql://user:pass@db:5432/app",
            INITIAL_ADMIN_PASSWORD="a-strong-initial-password",
            UI_TEST_PUBLIC_BASE_URL="http://localhost:8080/api",
            _env_file=None,
        )


def test_production_requires_complete_smtp_when_enabled():
    with pytest.raises(ValidationError, match="UI_TEST_SMTP_PASSWORD"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a-production-secret",
            LLM_API_KEY="sk-real-key",
            DATABASE_URL="postgresql://user:pass@db:5432/app",
            INITIAL_ADMIN_PASSWORD="a-strong-initial-password",
            UI_TEST_PUBLIC_BASE_URL="https://reports.example.com/api",
            UI_TEST_SMTP_REQUIRED=True,
            UI_TEST_SMTP_HOST="smtp.example.com",
            UI_TEST_SMTP_USERNAME="sender@example.com",
            UI_TEST_SMTP_FROM="sender@example.com",
            _env_file=None,
        )
