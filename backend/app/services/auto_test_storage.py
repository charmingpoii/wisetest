"""Safe parsing for user-supplied pytest projects."""
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

from app.services.ui_script_storage import safe_relative


MAX_FILES = 500
MAX_FILE_BYTES = 1024 * 1024
MAX_EXTRACTED_BYTES = 20 * 1024 * 1024
ALLOWED_SUFFIXES = {".py", ".txt", ".toml", ".ini", ".cfg", ".json", ".yaml", ".yml", ".md"}
FORBIDDEN_PARTS = {".git", ".ssh", ".aws", "__pycache__", ".pytest_cache", ".venv", "venv"}
TEST_FILE_PATTERN = re.compile(r"(?:^|/)(?:test_[^/]+|[^/]+_test)\.py$")


def _validate_path(value: str, *, allow_env_example: bool = False) -> str:
    name = safe_relative(value)
    parts = PurePosixPath(name.casefold()).parts
    if any(
        part in FORBIDDEN_PARTS
        or part == ".env"
        or (part.startswith(".env.") and not (allow_env_example and part == ".env.example"))
        for part in parts
    ):
        raise ValueError("Project contains a forbidden path")
    if Path(name).suffix.casefold() not in ALLOWED_SUFFIXES and not (allow_env_example and name.casefold() == ".env.example"):
        raise ValueError("Project contains an unsupported file type")
    return name


def _decode(data: bytes, name: str) -> str:
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"File exceeds 1 MiB: {name}")
    try:
        value = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError(f"Project files must be UTF-8 text: {name}") from exc
    if "\0" in value:
        raise ValueError(f"Binary project file is forbidden: {name}")
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _validate_requirements(files: dict[str, str], *, strict_hashes: bool) -> None:
    for name, content in files.items():
        if PurePosixPath(name).name.casefold() not in {"requirements.txt", "requirements-dev.txt"}:
            continue
        for line_number, raw in enumerate(content.splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith(("-e", "--editable", "-r", "--requirement")) or " @ " in line or "://" in line:
                raise ValueError(f"Requirements must not use URLs, VCS, local paths or includes ({name}:{line_number})")
            requirement, *options = line.split()
            if not strict_hashes:
                if options or not re.fullmatch(
                    r"[A-Za-z0-9_.-]+(?:\[[A-Za-z0-9_,.-]+\])?(?:[<>=!~]=?[A-Za-z0-9_.+!-]+(?:,[<>=!~]=?[A-Za-z0-9_.+!-]+)*)?",
                    requirement,
                ):
                    raise ValueError(f"Unsupported generated dependency declaration ({name}:{line_number})")
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:\[[A-Za-z0-9_,.-]+\])?==[A-Za-z0-9_.+!-]+", requirement):
                raise ValueError(f"Every dependency must use an exact version ({name}:{line_number})")
            hashes = [item for item in options if item.startswith("--hash=sha256:")]
            if not hashes or any(not re.fullmatch(r"--hash=sha256:[a-fA-F0-9]{64}", item) for item in hashes):
                raise ValueError(f"Every dependency must include a SHA-256 hash ({name}:{line_number})")
            if len(hashes) != len(options):
                raise ValueError(f"Unsupported requirement option ({name}:{line_number})")


def validate_pytest_files(files: dict[str, str], *, strict_requirements: bool = True) -> dict[str, str]:
    if not files:
        raise ValueError("Pytest project is empty")
    if len(files) > MAX_FILES:
        raise ValueError("Pytest project contains too many files")
    normalized: dict[str, str] = {}
    folded_names: set[str] = set()
    total = 0
    for raw_name, content in files.items():
        name = _validate_path(raw_name, allow_env_example=not strict_requirements)
        if name.casefold() in folded_names:
            raise ValueError("Project contains duplicate or case-colliding paths")
        folded_names.add(name.casefold())
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds 1 MiB: {name}")
        total += len(encoded)
        if total > MAX_EXTRACTED_BYTES:
            raise ValueError("Pytest project exceeds extraction limit")
        normalized[name] = content.replace("\r\n", "\n").replace("\r", "\n")
    if not any(TEST_FILE_PATTERN.search(name) for name in normalized):
        raise ValueError("Project must contain at least one pytest test file")
    _validate_requirements(normalized, strict_hashes=strict_requirements)
    return normalized


def read_pytest_upload(upload: Path, filename: str) -> dict[str, str]:
    filename = safe_relative(filename)
    if "/" in filename or Path(filename).suffix.casefold() not in {".py", ".zip"}:
        raise ValueError("Upload a pytest .py file or .zip project")
    if upload.stat().st_size > MAX_EXTRACTED_BYTES:
        raise ValueError("Upload exceeds 20 MiB")
    if filename.casefold().endswith(".py"):
        return validate_pytest_files({filename: _decode(upload.read_bytes(), filename)})

    files: dict[str, str] = {}
    folded_names: set[str] = set()
    try:
        with zipfile.ZipFile(upload) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES:
                raise ValueError("Archive contains too many entries")
            total = 0
            for entry in entries:
                if entry.is_dir():
                    continue
                if "\\" in entry.orig_filename or "\0" in entry.orig_filename:
                    raise ValueError("Invalid archive path encoding")
                name = _validate_path(entry.filename)
                mode = entry.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if kind not in (0, stat.S_IFREG) or mode & 0o111:
                    raise ValueError("Archive links, special and executable files are forbidden")
                if entry.flag_bits & 1:
                    raise ValueError("Encrypted archives are unsupported")
                total += entry.file_size
                if entry.file_size > MAX_FILE_BYTES or total > MAX_EXTRACTED_BYTES or entry.file_size > max(1, entry.compress_size) * 200:
                    raise ValueError("Archive exceeds extraction limits")
                if name.casefold() in folded_names:
                    raise ValueError("Archive contains duplicate or case-colliding paths")
                folded_names.add(name.casefold())
                files[name] = _decode(archive.read(entry), name)
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise ValueError("Invalid or unsupported pytest archive") from exc
    return validate_pytest_files(files)
