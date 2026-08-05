from io import BytesIO
from pathlib import Path

import pytest

from app.core.config import settings
from app.core.uploads import save_managed_upload
from app.services.storage_service import LocalStorage


def test_upload_uses_managed_name_and_sanitizes_original(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    original, stored, path, size = save_managed_upload(
        BytesIO(b"content"),
        "../../requirements.md",
        allowed_extensions={".md"},
        max_size=1024,
        prefix="outline_",
    )

    assert original == "requirements.md"
    assert stored.startswith("outline_") and stored.endswith(".md")
    assert Path(path).parent == tmp_path.resolve()
    assert Path(path).read_bytes() == b"content"
    assert size == 7


def test_oversized_upload_removes_partial_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    with pytest.raises(ValueError, match="exceeds"):
        save_managed_upload(
            BytesIO(b"too large"),
            "document.txt",
            allowed_extensions={".txt"},
            max_size=3,
        )

    assert list(tmp_path.iterdir()) == []


def test_upload_rejects_unlisted_extension(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="Unsupported"):
        save_managed_upload(
            BytesIO(b"content"),
            "payload.exe",
            allowed_extensions={".md"},
            max_size=1024,
        )


def test_local_storage_accepts_legacy_uploads_prefix(tmp_path, monkeypatch):
    upload_root = tmp_path / "uploads"
    upload_root.mkdir()
    source = upload_root / "legacy.docx"
    source.write_bytes(b"legacy")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_root))

    assert LocalStorage().path("uploads/legacy.docx") == source.resolve()
