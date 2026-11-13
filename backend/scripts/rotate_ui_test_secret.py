"""Re-encrypt UI test credentials before rotating the application secret."""

from __future__ import annotations

import os

from app.core.config import settings
from app.db.models import UITestScenario
from app.db.session import SessionLocal
from app.services.ui_test_service import decrypt_scenario_credentials, rotate_scenario_credentials


def main() -> None:
    new_secret = os.getenv("NEW_SECRET_KEY")
    if not new_secret:
        raise SystemExit("NEW_SECRET_KEY is required")
    if new_secret == settings.SECRET_KEY:
        raise SystemExit("NEW_SECRET_KEY must differ from the current SECRET_KEY")

    db = SessionLocal()
    try:
        rotated = rotate_scenario_credentials(
            db,
            old_secret=settings.SECRET_KEY,
            new_secret=new_secret,
        )
        scenarios = (
            db.query(UITestScenario)
            .filter(UITestScenario.auth_credentials_encrypted.isnot(None))
            .all()
        )
        for scenario in scenarios:
            decrypt_scenario_credentials(scenario, secret_key=new_secret)
        print(f"rotated_credentials={rotated} verified_credentials={len(scenarios)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
