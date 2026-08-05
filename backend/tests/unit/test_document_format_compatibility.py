from pathlib import Path
from types import SimpleNamespace
import zipfile

from app.core.config import settings
from app.services.preview_conversion_service import convert_office_file
from app.services.preview_service import build_preview


def test_office_conversion_uses_managed_temporary_directory(tmp_path, monkeypatch):
    upload_root = tmp_path / "uploads"
    upload_root.mkdir()
    source = upload_root / "legacy.doc"
    source.write_bytes(b"legacy")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_root))
    monkeypatch.setattr("app.services.preview_conversion_service.shutil.which", lambda _: "/usr/bin/soffice")

    def fake_run(command, **_kwargs):
        output_dir = Path(command[command.index("--outdir") + 1])
        (output_dir / "legacy.docx").write_bytes(b"converted")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr("app.services.preview_conversion_service.subprocess.run", fake_run)
    with convert_office_file(str(source), "docx") as converted:
        converted_path = Path(converted)
        assert converted_path.read_bytes() == b"converted"
        assert upload_root in converted_path.parents
    assert not converted_path.exists()


def test_legacy_xmind_is_previewed(tmp_path):
    source = tmp_path / "legacy.xmind"
    content = """<?xml version="1.0" encoding="UTF-8"?>
    <xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0">
      <sheet><topic><title>根主题</title><children><topics><topic><title>子主题</title></topic></topics></children></topic></sheet>
    </xmap-content>"""
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("content.xml", content)

    document = SimpleNamespace(
        id=1,
        original_name="legacy.xmind",
        filename="legacy.xmind",
        file_path=str(source),
        file_type=".xmind",
    )
    preview = build_preview(document, str(source))
    assert preview["preview_type"] == "html"
    assert "根主题" in preview["html"]
    assert "子主题" in preview["html"]
