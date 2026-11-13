"""Bounded archive parsing; uploaded JavaScript is never imported by the API."""
import hashlib
import json
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from app.core.config import settings


SPEC_SUFFIXES = (".spec.ts", ".spec.js", ".spec.mjs", ".spec.cjs")


def validate_pre_submit_source(source: str) -> list[str]:
    """Reject obvious submit/confirmation clicks in a pre-submit script."""
    patterns = (
        r"(?:getByRole|getByText|getByLabel|getByTestId|locator)\s*\([\s\S]{0,500}?(?:提交|确认申请|确认订阅|确认)[\s\S]{0,80}?\)\s*\.\s*(?:click|press)\s*\(",
        r"(?:click|press)\s*\(\s*[`'\"][^`'\"]*(?:提交|确认申请|确认订阅|确认)[^`'\"]*[`'\"]\s*\)",
    )
    return ["pre_submit_forbidden_action"] if any(re.search(pattern, source, re.IGNORECASE) for pattern in patterns) else []
FORBIDDEN_PARTS = {"node_modules", ".git", ".npmrc", ".env", ".ssh", ".aws"}
FORBIDDEN_SUFFIXES = {".zip", ".gz", ".tgz", ".tar", ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".node", ".bat", ".cmd", ".ps1", ".sh"}


def safe_relative(value: str) -> str:
    parts = value.split("/")
    if not value or len(value) > 1000 or "\\" in value or any(p in {"", ".", ".."} for p in parts):
        raise ValueError("Invalid relative project path")
    for part in parts:
        if re.search(r'[\x00-\x1f<>:"|?*]', part) or part.endswith((" ", ".")) or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part):
            raise ValueError("Invalid project filename")
    return PurePosixPath(value).as_posix()


def validate_project_path(value: str) -> str:
    name = safe_relative(value)
    folded = name.casefold()
    parts = PurePosixPath(folded).parts
    if any(part in FORBIDDEN_PARTS or part.startswith(".env.") for part in parts):
        raise ValueError("Project path is forbidden")
    if PurePosixPath(folded).suffix in FORBIDDEN_SUFFIXES:
        raise ValueError("Project file type is forbidden")
    return name


def storage_root() -> Path:
    root = Path(settings.UPLOAD_DIR).resolve() / "ui-script-assets"
    root.mkdir(parents=True, exist_ok=True)
    return root


def managed_path(key: str) -> Path:
    path = (storage_root() / safe_relative(key)).resolve()
    if not path.is_relative_to(storage_root()) or path.is_symlink():
        raise ValueError("Invalid asset path")
    return path


def _json_file(root: Path, name: str) -> dict:
    try:
        content = json.loads((root / name).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f"Missing or invalid {name}") from exc
    if not isinstance(content, dict):
        raise ValueError(f"Invalid {name}")
    return content


def validate_dependencies(root: Path) -> str:
    package = _json_file(root, "package.json")
    lock = _json_file(root, "package-lock.json")
    if lock.get("lockfileVersion") not in (2, 3) or not isinstance(lock.get("packages"), dict):
        raise ValueError("package-lock.json must use lockfileVersion 2 or 3")
    packages = lock["packages"]
    if "" not in packages or not isinstance(packages[""], dict):
        raise ValueError("Lockfile root package is missing")
    for group in ("dependencies", "devDependencies", "optionalDependencies"):
        if package.get(group, {}) != packages[""].get(group, {}):
            raise ValueError("package.json and lockfile dependencies differ")

    for filename in root.rglob("package.json"):
        manifest = _json_file(filename.parent, "package.json")
        for group in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            dependencies = manifest.get(group, {})
            if not isinstance(dependencies, dict):
                raise ValueError("Invalid dependencies")
            for spec in dependencies.values():
                if not isinstance(spec, str):
                    raise ValueError("Invalid dependency specifier")
                if spec.startswith("file:"):
                    target = (filename.parent / spec[5:]).resolve()
                    if not target.is_relative_to(root.resolve()) or not (target / "package.json").is_file():
                        raise ValueError("Local dependency must be a workspace inside the uploaded project")
                elif not re.fullmatch(r"[a-zA-Z0-9.*+~^<>=| -]+", spec):
                    raise ValueError("Only npm registry versions and local workspaces are supported")

    for location, entry in packages.items():
        if not isinstance(entry, dict):
            raise ValueError("Invalid lockfile package entry")
        if location:
            safe_relative(location)
        resolved = entry.get("resolved")
        if entry.get("link"):
            if not isinstance(resolved, str):
                raise ValueError("Invalid workspace link")
            target = root / safe_relative(resolved)
            if not (target / "package.json").is_file():
                raise ValueError("Workspace link target is missing")
        elif resolved:
            if not isinstance(resolved, str):
                raise ValueError("Invalid dependency URL")
            parsed = urlsplit(resolved)
            if parsed.scheme != "https" or parsed.hostname != "registry.npmjs.org" or parsed.port not in (None, 443) or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("Locked packages must use https://registry.npmjs.org")
            if not re.fullmatch(r"sha512-[A-Za-z0-9+/]+={0,2}", entry.get("integrity", "")):
                raise ValueError("Locked registry packages require SHA-512 integrity")
        elif location and "node_modules" in PurePosixPath(location).parts:
            raise ValueError("Registry dependency has no locked source")
    return hashlib.sha256((root / "package-lock.json").read_bytes()).hexdigest()


def _unpack(upload: Path, destination: Path):
    try:
        with zipfile.ZipFile(upload) as archive:
            entries = archive.infolist()
            if len(entries) > settings.UI_SCRIPT_MAX_FILES:
                raise ValueError("Archive contains too many entries")
            total = 0
            seen = set()
            for entry in entries:
                if "\\" in entry.orig_filename or "\0" in entry.orig_filename:
                    raise ValueError("Invalid archive path encoding")
                name = validate_project_path(entry.filename.rstrip("/") if entry.is_dir() else entry.filename)
                folded = name.casefold()
                if folded in seen:
                    raise ValueError("Duplicate or case-colliding archive path")
                seen.add(folded)
                mode = entry.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if kind not in (0, stat.S_IFREG, stat.S_IFDIR) or (not entry.is_dir() and mode & 0o111):
                    raise ValueError("Archive links, special or executable files are forbidden")
                if entry.flag_bits & 1:
                    raise ValueError("Encrypted archives are unsupported")
                total += entry.file_size
                if entry.file_size > settings.UI_SCRIPT_MAX_FILE_BYTES or total > settings.UI_SCRIPT_MAX_EXTRACTED_BYTES or entry.file_size > max(1, entry.compress_size) * 200:
                    raise ValueError("Archive exceeds extraction limits")
                path = destination / name
                if entry.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, path.open("xb") as target:
                    remaining = entry.file_size
                    while chunk := source.read(min(65536, remaining + 1)):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValueError("Archive size mismatch")
                        target.write(chunk)
                if remaining:
                    raise ValueError("Archive size mismatch")
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise ValueError("Invalid or unsupported project archive") from exc


def prepare_import(upload: Path, filename: str, entrypoint: str | None = None, config_path: str | None = None) -> dict:
    filename = safe_relative(filename)
    if "/" in filename or not filename.endswith((*SPEC_SUFFIXES, ".zip")):
        raise ValueError("Upload a .spec.ts, .spec.js, .spec.mjs or .zip file")
    if upload.stat().st_size > settings.UI_SCRIPT_MAX_UPLOAD_BYTES:
        raise ValueError("Upload exceeds size limit")
    with tempfile.TemporaryDirectory(prefix="import-", dir=storage_root()) as directory:
        root = Path(directory)
        source_type = "playwright_project" if filename.endswith(".zip") else "single_spec"
        lock_hash = None
        if source_type == "single_spec":
            if upload.stat().st_size > 1048576:
                raise ValueError("Single spec exceeds 1 MiB")
            try:
                source = upload.read_text(encoding="utf-8-sig")
            except UnicodeError as exc:
                raise ValueError("Spec must be UTF-8 text") from exc
            if not source.strip() or "\0" in source:
                raise ValueError("Spec is empty or binary")
            (root / filename).write_text(source, encoding="utf-8")
            entrypoint = filename
            config_path = None
        else:
            _unpack(upload, root)
            # Accept both root-level projects and ZIPs with one enclosing folder.
            children = list(root.iterdir())
            if len(children) == 1 and children[0].is_dir():
                root = children[0]
            lock_hash = validate_dependencies(root)
            specs = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name.endswith(SPEC_SUFFIXES))
            if entrypoint is None:
                if len(specs) != 1:
                    raise ValueError("Select an explicit spec entrypoint for projects with zero or multiple specs")
                entrypoint = specs[0]
            entrypoint = safe_relative(entrypoint)
            if not entrypoint.endswith(SPEC_SUFFIXES) or not (root / entrypoint).is_file():
                raise ValueError("Spec entrypoint was not found in the project")
            if config_path:
                config_path = safe_relative(config_path)
                if not (root / config_path).is_file():
                    raise ValueError("Playwright config was not found")
            else:
                configs = [p.name for p in root.glob("playwright.config.*") if p.suffix in {".ts", ".js", ".mjs", ".cjs"}]
                if len(configs) > 1:
                    raise ValueError("Select an explicit Playwright config")
                config_path = configs[0] if configs else None
        manifest = []
        for path in sorted(root.rglob("*")):
            if path.is_file():
                data = path.read_bytes()
                if data.startswith((b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe")):
                    raise ValueError("Binary executables are forbidden")
                manifest.append({"path": path.relative_to(root).as_posix(), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        digest = hashlib.sha256(json.dumps({"files": manifest, "entrypoint": entrypoint, "config_path": config_path}, sort_keys=True).encode()).hexdigest()
        key = f"sources/{digest}"
        target = managed_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            # Publish only complete trees; concurrent identical uploads are harmless.
            staging = Path(tempfile.mkdtemp(prefix="publish-", dir=target.parent))
            try:
                shutil.copytree(root, staging, dirs_exist_ok=True)
                try:
                    staging.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
        return {"source_type": source_type, "entrypoint": entrypoint, "config_path": config_path, "bundle_path": key, "source_hash": digest, "dependency_lock_hash": lock_hash, "file_manifest": manifest, "validation_results": {"import": "passed", "execution": "not_run"}}
