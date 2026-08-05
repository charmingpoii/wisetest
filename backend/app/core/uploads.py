from pathlib import Path
from typing import BinaryIO, Iterable
from uuid import uuid4

from app.core.config import settings


def sanitize_upload_name(filename: str | None) -> str:
    name = (filename or "upload").replace("\\", "/").split("/")[-1].strip()
    return name or "upload"


def save_managed_upload(
    file: BinaryIO,
    original_filename: str | None,
    *,
    allowed_extensions: Iterable[str],
    max_size: int,
    prefix: str = "",
) -> tuple[str, str, str, int]:
    """Stream an upload into managed storage with a generated, collision-safe name."""
    original_name = sanitize_upload_name(original_filename)
    extension = Path(original_name).suffix.lower()
    allowed = {item.lower() for item in allowed_extensions}
    if extension not in allowed:
        raise ValueError(f"Unsupported file extension: {extension or '(none)'}")

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    upload_root.mkdir(parents=True, exist_ok=True)
    stored_name = f"{prefix}{uuid4().hex}{extension}"
    destination = upload_root / stored_name
    size = 0

    try:
        file.seek(0)
        with destination.open("wb") as output:
            while chunk := file.read(1024 * 1024):
                size += len(chunk)
                if size > max_size:
                    raise ValueError(f"File exceeds the {max_size // 1024 // 1024}MB limit")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    return original_name, stored_name, str(destination), size
