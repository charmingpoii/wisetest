from datetime import UTC, datetime, timedelta
import io
import tarfile
from types import SimpleNamespace

import pytest

from app.services.ui_script_service import _duration_ms, _safe_extract_artifacts


def test_duration_ms_handles_postgres_naive_start_and_aware_finish():
    started = datetime(2026, 9, 15, 6, 0, 0)
    finished = datetime(2026, 9, 15, 6, 0, 1, 500000, tzinfo=UTC)

    assert _duration_ms(started, finished) == 1500


def test_duration_ms_normalizes_offsets_and_clamps_negative_values():
    started = datetime(2026, 9, 15, 14, 0, 0, tzinfo=UTC) + timedelta(hours=1)
    finished = datetime(2026, 9, 15, 14, 59, 59, tzinfo=UTC)

    assert _duration_ms(started, finished) == 0


def artifact_tar(name: str, content: bytes = b"result") -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    return stream.getvalue()


def test_safe_extract_artifacts_accepts_gnu_tar_relative_prefix(tmp_path):
    files = _safe_extract_artifacts(artifact_tar("./result.json"), tmp_path)

    assert files == [tmp_path / "result.json"]
    assert files[0].read_bytes() == b"result"


def test_safe_extract_artifacts_rejects_traversal_after_prefix_normalization(tmp_path):
    with pytest.raises(ValueError, match="Invalid relative project path"):
        _safe_extract_artifacts(artifact_tar("./../escape.txt"), tmp_path)

    assert not (tmp_path.parent / "escape.txt").exists()


def test_script_report_embeds_image_artifacts_and_keeps_download_links(tmp_path, monkeypatch):
    from app.services import ui_test_service

    monkeypatch.setattr(ui_test_service.settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(ui_test_service.settings, "UI_TEST_PUBLIC_BASE_URL", "http://testserver")
    image = tmp_path / "ui-tests" / "task-42" / "script" / "artifacts" / "finished.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"png")
    run = SimpleNamespace(
        case_version_id=None,
        status="passed",
        duration_ms=12,
        result={"artifacts": [{"name": "finished.png", "path": str(image)}]},
    )
    task = SimpleNamespace(
        id=42,
        name="Screenshot report",
        status="passed",
        aggregate={"total": 1, "passed": 1},
        case_runs=[run],
    )

    _, report = ui_test_service._build_report(task)
    content = report.read_text(encoding="utf-8")

    assert "<img" in content
    assert "finished.png" in content
    assert "/ui-test/public/execution-tasks/42/artifacts/" in content
