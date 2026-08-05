from __future__ import annotations

import hashlib
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import tempfile

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Document
from app.services.job_service import enqueue_job
from app.services.storage_service import get_storage, materialize_document


CONVERTIBLE_OFFICE_TYPES = {".doc", ".docx", ".xls"}


def file_hash(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


@contextmanager
def convert_office_file(source_path: str, target_format: str):
    """Convert one Office file inside the managed upload root and clean it up."""
    executable = shutil.which("libreoffice") or shutil.which("soffice")
    if not executable:
        raise RuntimeError("LibreOffice is not installed in the preview worker")
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    normalized_format = target_format.lstrip(".").lower()
    with tempfile.TemporaryDirectory(prefix="office-convert-", dir=settings.UPLOAD_DIR) as output_dir:
        result = subprocess.run(
            [executable, "--headless", "--convert-to", normalized_format, "--outdir", output_dir, source_path],
            capture_output=True,
            text=True,
            timeout=settings.PREVIEW_CONVERSION_TIMEOUT_SECONDS,
            check=False,
        )
        output_path = Path(output_dir) / f"{Path(source_path).stem}.{normalized_format}"
        if result.returncode != 0 or not output_path.exists():
            detail = (result.stderr or result.stdout or "LibreOffice did not produce an output file").strip()
            raise RuntimeError(detail[:1000])
        yield str(output_path)


def enqueue_preview_conversion(db: Session, document: Document, *, force: bool = False):
    if document.file_type.lower() not in CONVERTIBLE_OFFICE_TYPES:
        raise ValueError("This document format does not use Office conversion")
    if document.preview_status == "completed" and document.preview_storage_key and not force:
        return None
    document.preview_status = "pending"
    document.preview_error = None
    db.commit()
    return enqueue_job(
        db,
        "document.preview.convert",
        {"document_id": document.id},
        created_by=document.uploaded_by,
        dedupe_key=f"document.preview.convert:{document.id}",
        run_inline=False,
    )


def convert_document_preview(db: Session, document_id: int) -> None:
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        return
    document.preview_status = "processing"
    document.preview_error = None
    db.commit()

    with materialize_document(document) as source_path:
        source_hash = file_hash(source_path)
        with convert_office_file(source_path, "pdf") as output_path:
            backend = document.storage_backend or settings.STORAGE_BACKEND
            key = f"previews/{document.id}/{source_hash}.pdf"
            storage = get_storage(backend)
            old_backend = document.preview_storage_backend
            old_key = document.preview_storage_key
            storage.put_file(key, output_path, "application/pdf")
            document.preview_storage_backend = backend
            document.preview_storage_key = key
            document.preview_mime_type = "application/pdf"
            document.preview_source_hash = source_hash
            document.preview_status = "completed"
            document.preview_error = None
            db.commit()
            if old_key and old_key != key:
                try:
                    get_storage(old_backend).delete(old_key)
                except Exception:
                    pass


def get_preview_artifact(document: Document):
    if document.preview_status != "completed" or not document.preview_storage_key:
        raise FileNotFoundError("Preview artifact is unavailable")
    return get_storage(document.preview_storage_backend), document.preview_storage_key
