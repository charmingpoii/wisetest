"""Storage adapters for legacy local files and optional S3-compatible storage."""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
import tempfile
from typing import BinaryIO, Protocol

from app.core.config import settings
from app.core.files import resolve_managed_file


@dataclass
class StoredObject:
    body: BinaryIO
    size: int | None = None
    content_type: str | None = None


class StorageBackend(Protocol):
    name: str

    def open(self, key: str) -> StoredObject: ...
    def put_file(self, key: str, source: str, content_type: str | None = None) -> None: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    name = "local"

    def _path(self, key: str) -> Path:
        upload_root = Path(settings.UPLOAD_DIR).resolve()
        candidate = Path(key.replace("\\", "/"))
        if not candidate.is_absolute():
            direct = upload_root / candidate
            if not direct.exists():
                parts = candidate.parts
                root_marker = upload_root.name.casefold()
                marker_index = next(
                    (index for index, part in enumerate(parts) if part.casefold() == root_marker),
                    None,
                )
                if marker_index is not None and marker_index + 1 < len(parts):
                    candidate = Path(*parts[marker_index + 1:])
            candidate = upload_root / candidate
        return resolve_managed_file(str(candidate), [settings.UPLOAD_DIR])

    def open(self, key: str) -> StoredObject:
        path = self._path(key)
        handle = path.open("rb")
        return StoredObject(handle, path.stat().st_size)

    def put_file(self, key: str, source: str, content_type: str | None = None) -> None:
        source_path = resolve_managed_file(source, [settings.UPLOAD_DIR])
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source_path != destination:
            destination.write_bytes(source_path.read_bytes())

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def path(self, key: str) -> Path:
        return self._path(key)


class S3Storage:
    name = "s3"

    def __init__(self) -> None:
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover - optional production dependency
            raise RuntimeError("boto3 is required when STORAGE_BACKEND=s3") from exc
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            region_name=settings.S3_REGION,
        )
        self.bucket = settings.S3_BUCKET

    def open(self, key: str) -> StoredObject:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return StoredObject(
            response["Body"],
            response.get("ContentLength"),
            response.get("ContentType"),
        )

    def put_file(self, key: str, source: str, content_type: str | None = None) -> None:
        extra = {"ContentType": content_type} if content_type else None
        self.client.upload_file(source, self.bucket, key, ExtraArgs=extra or {})

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


def get_storage(name: str | None = None) -> StorageBackend:
    backend = (name or settings.STORAGE_BACKEND or "local").lower()
    if backend in {"s3", "minio"}:
        return S3Storage()
    if backend != "local":
        raise ValueError(f"Unsupported storage backend: {backend}")
    return LocalStorage()


def document_storage_key(document) -> str:
    """Use the new key when present and fall back to legacy file_path."""
    return document.storage_key or document.file_path


@contextmanager
def materialize_document(document):
    """Yield a local path for parsers that cannot consume object streams."""
    storage = get_storage(document.storage_backend)
    key = document_storage_key(document)
    if isinstance(storage, LocalStorage):
        yield str(storage.path(key))
        return

    stored = storage.open(key)
    suffix = Path(document.original_name or document.file_path).suffix
    temporary = tempfile.NamedTemporaryFile(
        prefix="document-", suffix=suffix, delete=False, dir=settings.UPLOAD_DIR
    )
    try:
        with temporary:
            while chunk := stored.body.read(1024 * 1024):
                temporary.write(chunk)
        yield temporary.name
    finally:
        stored.body.close()
        Path(temporary.name).unlink(missing_ok=True)
