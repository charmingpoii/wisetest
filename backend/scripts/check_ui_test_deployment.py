"""Validate the effective deployment settings without printing secrets."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import DEFAULT_SECRET_KEY, PRODUCTION_ENVS, settings
from app.db.session import SessionLocal


def _public_host() -> str:
    return (urlparse(settings.UI_TEST_PUBLIC_BASE_URL).hostname or "").lower().rstrip(".")


def validate_settings() -> list[str]:
    errors: list[str] = []
    if not settings.SECRET_KEY or settings.SECRET_KEY == DEFAULT_SECRET_KEY:
        errors.append("SECRET_KEY must be explicitly configured")
    if settings.APP_ENV.lower() in PRODUCTION_ENVS and _public_host() in {"localhost", "127.0.0.1", "::1"}:
        errors.append("UI_TEST_PUBLIC_BASE_URL must be reachable by report recipients")
    if settings.UI_TEST_SMTP_REQUIRED:
        smtp_values = {
            "UI_TEST_SMTP_HOST": settings.UI_TEST_SMTP_HOST,
            "UI_TEST_SMTP_USERNAME": settings.UI_TEST_SMTP_USERNAME,
            "UI_TEST_SMTP_PASSWORD": settings.UI_TEST_SMTP_PASSWORD,
            "UI_TEST_SMTP_FROM": settings.UI_TEST_SMTP_FROM,
        }
        errors.extend(f"{name} must be configured when SMTP is required" for name, value in smtp_values.items() if not value)
    return errors


def check_database() -> None:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()


def main() -> int:
    errors = validate_settings()
    if not errors:
        try:
            check_database()
        except Exception as exc:  # pragma: no cover - exercised by deployment
            errors.append(f"database connectivity check failed: {type(exc).__name__}")
    if errors:
        print(json.dumps({"status": "failed", "errors": errors}, ensure_ascii=True))
        return 1
    print(
        json.dumps(
            {
                "status": "ok",
                "environment": settings.APP_ENV,
                "public_host": _public_host(),
                "smtp_required": settings.UI_TEST_SMTP_REQUIRED,
                "smtp_configured": bool(
                    settings.UI_TEST_SMTP_HOST
                    and settings.UI_TEST_SMTP_USERNAME
                    and settings.UI_TEST_SMTP_PASSWORD
                    and settings.UI_TEST_SMTP_FROM
                ),
            },
            ensure_ascii=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
