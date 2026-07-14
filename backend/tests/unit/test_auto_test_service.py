"""Unit tests for auto_test_service helpers."""
import tempfile
from pathlib import Path
from unittest.mock import patch

from app.services.auto_test_service import (
    _write_conftest,
    generate_tests_for_spec,
    _run_pytest,
)


def test_write_conftest_creates_fixture_file():
    with tempfile.TemporaryDirectory() as tmp:
        scripts_dir = Path(tmp)
        conftest = _write_conftest(scripts_dir)
        assert conftest.exists()
        content = conftest.read_text(encoding="utf-8")
        assert "@pytest.fixture(scope=\"function\")" in content
        assert "def client():" in content
        assert "def authorized_client(client):" in content
        assert "from app.main import app" in content


def test_generate_tests_for_spec_writes_conftest():
    with tempfile.TemporaryDirectory() as tmp:
        scripts_dir = Path(tmp)
        spec = {
            "paths": {
                "/health": {
                    "get": {
                        "summary": "Health check",
                        "parameters": [],
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            }
        }
        with patch("app.services.auto_test_service._call_llm_for_test_code", return_value="def test_health(client):\n    pass"):
            generated = generate_tests_for_spec(spec, scripts_dir)

        assert (scripts_dir / "conftest.py").exists()
        assert (scripts_dir / "__init__.py").exists()
        assert any("test_health" in f.read_text(encoding="utf-8") for f in generated)


def test_run_pytest_handles_empty_directory():
    with tempfile.TemporaryDirectory() as tmp:
        scripts_dir = Path(tmp)
        total, passed, failed, skipped, failures, errors = _run_pytest(scripts_dir)
        assert total == 0
        assert passed == 0
        assert failed == 0
        assert skipped == 0
        assert failures == []
        assert errors == []
