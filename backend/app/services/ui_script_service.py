"""Script asset lifecycle and encrypted environment profiles."""
import io
import json
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import zipfile
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.time import utc_now
from app.db.models import (
    UITestCaseRun,
    UITestEnvironmentProfile,
    UITestExecutionTask,
    UITestNotificationOutbox,
    UITestScriptAsset,
    UITestScriptBuild,
    UITestScriptVersion,
    UITestSchedule,
    User,
)
from app.schemas.ui_script import EnvironmentInput, ScriptAIChangeProposal, ScriptAIChangeProposalOut, SourceChangesetInput
from app.services.ui_script_storage import managed_path, prepare_import, safe_relative, storage_root, validate_pre_submit_source, validate_project_path
from app.services.ui_test_service import (
    _artifact_root,
    _build_report,
    _credential_cipher,
    _record_artifact,
    _redact_diagnostic,
    _sha,
    _task_artifact_expiry,
)
from app.services.job_service import enqueue_job


def owned_query(db: Session, model, user: User):
    query = db.query(model)
    if not (user.role and user.role.is_system and user.role.name == "super_admin"):
        query = query.filter(model.created_by == user.id)
    return query


def _duration_ms(started_at, finished_at) -> int:
    started = started_at.replace(tzinfo=UTC) if started_at.tzinfo is None else started_at.astimezone(UTC)
    finished = finished_at.replace(tzinfo=UTC) if finished_at.tzinfo is None else finished_at.astimezone(UTC)
    return max(0, int((finished - started).total_seconds() * 1000))


def asset_for_user(db, asset_id, user):
    asset = owned_query(db, UITestScriptAsset, user).options(selectinload(UITestScriptAsset.versions)).filter(UITestScriptAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(404, "Script asset not found")
    return asset


def version_for_user(db, asset_id, version_id, user):
    asset = asset_for_user(db, asset_id, user)
    version = next((v for v in asset.versions if v.id == version_id), None)
    if not version:
        raise HTTPException(404, "Script version not found")
    return asset, version


def import_script(db, *, user, upload: Path, filename, name, entrypoint=None, config_path=None, execution_mode="standard", asset_id=None):
    if not name.strip() or len(name) > 255:
        raise ValueError("Asset name must contain 1 to 255 characters")
    if execution_mode not in {"standard", "pre_submit"}:
        raise ValueError("Execution mode must be standard or pre_submit")
    asset = asset_for_user(db, asset_id, user) if asset_id else None
    if asset and asset.archived_at:
        raise ValueError("Asset is archived")
    # Serialize version allocation for concurrent re-imports of one asset.
    if asset:
        db.query(UITestScriptAsset).filter_by(id=asset.id).with_for_update().one()
    details = prepare_import(upload, filename, entrypoint, config_path)
    if asset and asset.source_type != details["source_type"]:
        raise ValueError("Asset source type cannot change across versions")
    if not asset:
        asset = UITestScriptAsset(name=name.strip(), source_type=details["source_type"], created_by=user.id)
        db.add(asset)
        db.flush()
    versions = db.query(UITestScriptVersion).filter_by(asset_id=asset.id).all()
    version = UITestScriptVersion(asset_id=asset.id, version_number=max((v.version_number for v in versions), default=0) + 1, created_by=user.id, execution_mode=execution_mode, **details)
    db.add(version)
    db.commit()
    db.expire_all()
    return asset_for_user(db, asset.id, user)


class SourceConflictError(ValueError):
    pass


def apply_source_changeset(db, asset_id: int, version_id: int, *, payload: SourceChangesetInput, user: User):
    asset, version = version_for_user(db, asset_id, version_id, user)
    if asset.archived_at:
        raise ValueError("Asset is archived")
    if version.source_hash != payload.expected_source_hash:
        raise SourceConflictError("The source version changed; refresh before applying this changeset")

    with tempfile.TemporaryDirectory(prefix="changeset-", dir=storage_root()) as directory:
        root = Path(directory) / "project"
        shutil.copytree(managed_path(version.bundle_path), root)
        for change in payload.changes:
            relative = validate_project_path(change.path)
            if version.source_type == "single_spec" and relative != version.entrypoint:
                raise ValueError("A single-file script can only change its entrypoint")
            target = (root / relative).resolve()
            if root.resolve() not in target.parents:
                raise ValueError("Invalid source path")
            if change.content is None:
                if relative == version.entrypoint:
                    raise ValueError("The script entrypoint cannot be deleted")
                if target.is_dir():
                    raise ValueError("Changesets can only delete files")
                target.unlink(missing_ok=True)
                continue
            if "\0" in change.content:
                raise ValueError("Binary source content is forbidden")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(change.content, encoding="utf-8", newline="\n")

        if version.source_type == "single_spec":
            upload = root / version.entrypoint
            filename = version.entrypoint
        else:
            upload = Path(directory) / "project.zip"
            with zipfile.ZipFile(upload, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        archive.write(path, path.relative_to(root).as_posix())
            filename = "project.zip"

        details = prepare_import(upload, filename, version.entrypoint, version.config_path)
        if details["source_hash"] == version.source_hash:
            raise ValueError("Changeset does not change the source")
        return import_script(
            db,
            user=user,
            upload=upload,
            filename=filename,
            name=asset.name,
            entrypoint=version.entrypoint,
            config_path=version.config_path,
            execution_mode=version.execution_mode,
            asset_id=asset.id,
        )


def read_source(version, filename):
    filename = safe_relative(filename)
    item = next((f for f in version.file_manifest if f["path"] == filename), None)
    if not item:
        raise HTTPException(404, "Source file not found")
    if item["size"] > 1048576:
        raise ValueError("Source viewer is limited to 1 MiB per file")
    root = managed_path(version.bundle_path)
    path = (root / filename).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Invalid source path")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise ValueError("Binary files cannot be viewed as source") from exc


def propose_ai_script_changes(db: Session, *, asset: UITestScriptAsset, version: UITestScriptVersion, prompt: str) -> ScriptAIChangeProposalOut:
    from app.services.automation_memory_service import search_automation_memories
    from app.services.rag_service import rag_service

    allowed_suffixes = (".ts", ".js", ".mjs", ".cjs", ".json", ".yaml", ".yml")
    files = {}
    for item in version.file_manifest:
        path = item.get("path", "")
        if path.endswith(allowed_suffixes):
            files[path] = read_source(version, path)
    if len(files) > 30 or sum(len(value.encode("utf-8")) for value in files.values()) > 512 * 1024:
        raise ValueError("Project is too large for an AI changeset; select and edit files directly")
    memories = search_automation_memories(
        db,
        automation_type="ui",
        resource_type="ui_script_asset",
        resource_id=asset.id,
        query=prompt,
    )
    experience = [
        {"id": item.id, "problem": item.problem, "strategy": item.strategy, "scope": item.scope}
        for item in memories
    ]
    messages = [
        (
            "system",
            "You modify Playwright UI automation projects. Return only a JSON object matching target_json_schema. "
            "Use relative POSIX paths and complete UTF-8 file contents. Never include credentials or secrets. "
            "Keep the diff minimal and executable; null content deletes a file.",
        ),
        ("human", json.dumps({"request": prompt, "files": files, "verified_experience": experience, "target_json_schema": ScriptAIChangeProposal.model_json_schema()}, ensure_ascii=False)),
    ]
    try:
        response = rag_service.get_structured_llm(ScriptAIChangeProposal).invoke(messages)
        proposal = response if isinstance(response, ScriptAIChangeProposal) else ScriptAIChangeProposal.model_validate(response)
    except Exception as exc:
        raise ValueError("AI could not produce a valid structured changeset") from exc
    seen = set()
    resulting_paths = set(files)
    for change in proposal.changes:
        path = validate_project_path(change.path)
        if path.casefold() in seen:
            raise ValueError("AI changeset modifies the same path more than once")
        seen.add(path.casefold())
        if version.source_type == "single_spec" and path != version.entrypoint:
            raise ValueError("A single-file script can only change its entrypoint")
        if change.content is None:
            resulting_paths.discard(path)
        else:
            if "\0" in change.content:
                raise ValueError("AI changeset contains binary source content")
            resulting_paths.add(path)
    if version.entrypoint not in resulting_paths:
        raise ValueError("AI changeset cannot delete the script entrypoint")
    return ScriptAIChangeProposalOut(
        **proposal.model_dump(),
        expected_source_hash=version.source_hash,
        validation={"status": "passed", "checks": ["schema", "safe_paths", "entrypoint_preserved"]},
        memories_used=[item.id for item in memories],
    )


def profile_for_user(db, profile_id, user):
    item = owned_query(db, UITestEnvironmentProfile, user).filter_by(id=profile_id).first()
    if not item:
        raise HTTPException(404, "Environment profile not found")
    return item


def decrypt_environment(profile):
    if not profile.secret_variables_encrypted:
        return {}
    try:
        return json.loads(_credential_cipher().decrypt(profile.secret_variables_encrypted.encode("ascii")))
    except Exception as exc:
        raise ValueError("Environment secrets cannot be decrypted") from exc


def save_environment(db, payload: EnvironmentInput, user, profile_id=None):
    profile = profile_for_user(db, profile_id, user) if profile_id else UITestEnvironmentProfile(created_by=user.id)
    if profile.archived_at:
        raise ValueError("Environment is archived")
    secrets = decrypt_environment(profile)
    for key in payload.remove_secrets:
        secrets.pop(key, None)
    secrets.update({key: value.get_secret_value() for key, value in payload.secrets.items()})
    if set(secrets) & set(payload.variables):
        raise ValueError("Remove an existing secret before changing it to an ordinary variable")
    profile.name = payload.name
    profile.description = payload.description
    profile.variables = payload.variables
    profile.allowed_hosts = payload.allowed_hosts
    profile.secret_names = sorted(secrets)
    profile.secret_variables_encrypted = _credential_cipher().encrypt(json.dumps(secrets).encode()).decode("ascii") if secrets else None
    profile.revision = (profile.revision or 0) + 1
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def _build_log_path(build_id: int) -> Path:
    root = storage_root() / "build-logs"
    root.mkdir(parents=True, exist_ok=True)
    return root / f"build-{build_id}.log"


def _write_build_log(build: UITestScriptBuild, value: str) -> None:
    path = _build_log_path(build.id)
    path.write_text(_redact_diagnostic(value)[-100000:], encoding="utf-8")
    build.log_artifact_path = path.relative_to(storage_root()).as_posix()


def build_script_version(db, asset_id: int, version_id: int, *, user: User) -> UITestScriptVersion:
    asset, version = version_for_user(db, asset_id, version_id, user)
    if asset.archived_at or version.status in {"approved", "archived"}:
        raise ValueError("Archived or approved script versions cannot be rebuilt")
    if version.status == "building":
        raise ValueError("Script build is already running")

    if version.execution_mode == "pre_submit":
        violations = []
        for item in version.file_manifest:
            path = item.get("path", "")
            if not path.endswith((".ts", ".js", ".mjs", ".cjs")):
                continue
            source = Path(managed_path(version.bundle_path), path).read_text(encoding="utf-8")
            if validate_pre_submit_source(source):
                violations.append(path)
        if violations:
            version.validation_results = {
                **(version.validation_results or {}),
                "pre_submit_guard": "failed",
                "pre_submit_guard_files": violations,
            }
            db.commit()
            raise ValueError("Pre-submit script contains a forbidden submit or confirmation click")

    from app.services.ui_script_executor import SandboxError, build_snapshot, snapshot_cache_key

    key, image_id = snapshot_cache_key(version)
    cached = (
        db.query(UITestScriptBuild)
        .filter(
            UITestScriptBuild.cache_key == key,
            UITestScriptBuild.status == "passed",
            UITestScriptBuild.snapshot_path.isnot(None),
        )
        .order_by(UITestScriptBuild.id.desc())
        .first()
    )
    build = UITestScriptBuild(script_version_id=version.id, status="building", cache_key=key, created_by=user.id, started_at=utc_now())
    db.add(build)
    version.status = "building"
    db.commit()
    db.refresh(build)
    try:
        if cached:
            metadata = dict(cached.runtime_metadata or {})
            if not metadata.get("volume") or metadata.get("image_id") != image_id:
                raise ValueError("Cached dependency snapshot is incompatible with the current runner image")
            logs = f"Reused immutable dependency snapshot from build {cached.id}."
            build.cache_hit = True
        else:
            metadata, logs = build_snapshot(version)
        build.snapshot_path = str(metadata["volume"])
        build.runtime_metadata = metadata
        build.status = "passed"
        build.finished_at = utc_now()
        _write_build_log(build, logs)
        version.dependency_snapshot = metadata
        version.validation_results = {
            **(version.validation_results or {}),
            "build": "passed",
            **({"pre_submit_guard": "passed"} if version.execution_mode == "pre_submit" else {}),
        }
        version.status = "review_pending"
        asset.status = "review_pending"
        db.commit()
    except (SandboxError, OSError, ValueError) as exc:
        build.status = "build_failed"
        build.error_category = "sandbox_or_dependency"
        build.finished_at = utc_now()
        _write_build_log(build, str(exc))
        version.validation_results = {**(version.validation_results or {}), "build": "failed"}
        version.status = "build_failed"
        asset.status = "build_failed"
        db.commit()
        raise ValueError("Script build failed; inspect the redacted build log") from exc
    db.refresh(version)
    return version


def approve_script_version(db, asset_id: int, version_id: int, *, user: User, decision: str) -> UITestScriptVersion:
    asset, version = version_for_user(db, asset_id, version_id, user)
    if asset.archived_at:
        raise ValueError("Archived script assets cannot be approved")
    if decision not in {"approved", "rejected"}:
        raise ValueError("Approval decision is invalid")
    if version.status != "review_pending":
        raise ValueError("Only a successfully built script version can be reviewed")
    if decision == "approved" and not (version.dependency_snapshot or {}).get("volume"):
        raise ValueError("A dependency snapshot is required before approval")
    version.status = decision
    version.reviewed_by = user.id
    version.reviewed_at = utc_now()
    if decision == "approved":
        asset.approved_version_id = version.id
        asset.status = "approved"
    elif asset.approved_version_id == version.id:
        asset.approved_version_id = None
        asset.status = "draft"
    db.commit()
    db.refresh(version)
    return version


def create_script_execution_task(db, asset_id: int, version_id: int, *, payload, user: User) -> UITestExecutionTask:
    asset, version = version_for_user(db, asset_id, version_id, user)
    profile = profile_for_user(db, payload.environment_profile_id, user)
    if asset.archived_at or version.status != "approved":
        raise ValueError("Only approved script versions from active assets can be executed")
    if profile.archived_at:
        raise ValueError("Archived environments cannot be used")
    return _new_script_task(
        db,
        asset=asset,
        version=version,
        profile=profile,
        user_id=user.id,
        timeout_seconds=payload.timeout_seconds,
        retries=payload.retries,
        notify=payload.notify,
        recipients=payload.recipients,
    )


def _new_script_task(
    db,
    *,
    asset: UITestScriptAsset,
    version: UITestScriptVersion,
    profile: UITestEnvironmentProfile,
    user_id: int | None,
    timeout_seconds: int,
    retries: int,
    notify: bool | None = None,
    recipients: list[str] | None = None,
    schedule: UITestSchedule | None = None,
    trigger: str = "manual",
) -> UITestExecutionTask:
    task = UITestExecutionTask(
        scenario_id=None,
        schedule_id=schedule.id if schedule else None,
        script_version_id=version.id,
        environment_profile_id=profile.id,
        name=(f"{schedule.name} {utc_now().strftime('%Y-%m-%d %H:%M:%S')}" if schedule else f"{asset.name} v{version.version_number}"),
        case_version_ids=[],
        trigger=trigger,
        schedule=schedule.schedule if schedule else None,
        runner_config={
            "timeout_seconds": timeout_seconds,
            "retries": retries,
            "execution_mode": version.execution_mode,
            "environment_revision": profile.revision,
            "notify": bool(schedule and schedule.recipients) if notify is None else bool(notify and recipients),
            "recipients": list(schedule.recipients or []) if recipients is None and schedule else list(recipients or []),
        },
        created_by=user_id,
        status="queued",
    )
    db.add(task)
    db.flush()
    db.add(UITestCaseRun(task_id=task.id, case_version_id=None, status="queued"))
    db.commit()
    db.refresh(task)
    return task


def _next_schedule_time(expression: str, timezone: str):
    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Unknown schedule timezone") from exc
    expression = expression.strip()
    now = utc_now().astimezone(tz)
    match = re.fullmatch(r"@every\s+(\d+)", expression, re.I)
    if match:
        interval = max(60, int(match.group(1)))
        return interval, now.astimezone(UTC) + timedelta(seconds=interval)
    from croniter import croniter

    if not croniter.is_valid(expression):
        raise ValueError("Schedule must be a five-field Cron expression or @every <seconds>")
    return None, croniter(expression, now).get_next(type(now)).astimezone(UTC)


def create_script_schedule(db, asset_id: int, version_id: int, *, payload, user: User) -> UITestSchedule:
    asset, version = version_for_user(db, asset_id, version_id, user)
    profile = profile_for_user(db, payload.environment_profile_id, user)
    if asset.archived_at or version.status != "approved":
        raise ValueError("Only approved script versions from active assets can be scheduled")
    if profile.archived_at:
        raise ValueError("Archived environments cannot be used")
    interval, next_run = _next_schedule_time(payload.schedule, payload.timezone)
    schedule = UITestSchedule(
        scenario_id=None,
        script_version_id=version.id,
        environment_profile_id=profile.id,
        environment_profile_revision=profile.revision,
        name=payload.name.strip(),
        case_version_ids=[],
        runner_config={"timeout_seconds": payload.timeout_seconds, "retries": payload.retries, "execution_mode": version.execution_mode},
        schedule=payload.schedule.strip(),
        interval_seconds=interval,
        timezone=payload.timezone,
        recipients=payload.recipients,
        enabled=payload.enabled,
        next_run_at=next_run if payload.enabled else None,
        created_by=user.id,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return schedule


def update_script_schedule(db, schedule: UITestSchedule, *, payload) -> UITestSchedule:
    """Update mutable schedule fields without changing its pinned inputs."""
    if schedule.archived_at is not None:
        raise ValueError("Archived UI schedules cannot be updated")
    if not schedule.script_version_id or not schedule.environment_profile_id:
        raise ValueError("Script schedule is incomplete")

    version = db.get(UITestScriptVersion, schedule.script_version_id)
    profile = db.get(UITestEnvironmentProfile, schedule.environment_profile_id)
    if not version or version.status != "approved":
        raise ValueError("Pinned script version is no longer approved")
    if not profile or profile.archived_at or profile.revision != schedule.environment_profile_revision:
        raise ValueError("Pinned environment revision is no longer available")

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        schedule.name = payload.name.strip()
    if "recipients" in fields and payload.recipients is not None:
        schedule.recipients = payload.recipients

    expression = schedule.schedule
    timezone = schedule.timezone
    if "schedule" in fields and payload.schedule is not None:
        expression = payload.schedule.strip()
    if "timezone" in fields and payload.timezone is not None:
        timezone = payload.timezone.strip()
    if "schedule" in fields or "timezone" in fields:
        interval, next_run = _next_schedule_time(expression, timezone)
        schedule.schedule = expression
        schedule.timezone = timezone
        schedule.interval_seconds = interval
        schedule.next_run_at = next_run if schedule.enabled else None

    if "enabled" in fields and payload.enabled is not None:
        schedule.enabled = payload.enabled
        if schedule.enabled:
            _, next_run = _next_schedule_time(schedule.schedule, schedule.timezone)
            schedule.next_run_at = next_run
        else:
            schedule.next_run_at = None

    db.commit()
    db.refresh(schedule)
    return schedule


def archive_script_asset(db, asset_id: int, *, user: User) -> UITestScriptAsset:
    asset = asset_for_user(db, asset_id, user)
    if asset.archived_at is None:
        asset.archived_at = utc_now()
        asset.archived_by = user.id
        asset.status = "archived"
        version_ids = [version.id for version in asset.versions]
        if version_ids:
            schedules = db.query(UITestSchedule).filter(
                UITestSchedule.script_version_id.in_(version_ids),
                UITestSchedule.archived_at.is_(None),
            ).all()
            for schedule in schedules:
                schedule.enabled = False
                schedule.next_run_at = None
        db.commit()
        db.refresh(asset)
    return asset


def create_scheduled_script_task(db, schedule: UITestSchedule, *, trigger: str = "schedule") -> UITestExecutionTask | None:
    version = db.get(UITestScriptVersion, schedule.script_version_id)
    profile = db.get(UITestEnvironmentProfile, schedule.environment_profile_id)
    asset = db.get(UITestScriptAsset, version.asset_id) if version else None
    if (
        not asset
        or asset.archived_at
        or not version
        or version.status != "approved"
        or not profile
        or profile.archived_at
        or profile.revision != schedule.environment_profile_revision
    ):
        schedule.enabled = False
        schedule.next_run_at = None
        return None
    config = schedule.runner_config or {}
    try:
        timeout_seconds = min(max(int(config.get("timeout_seconds", 300)), 10), 1800)
    except (TypeError, ValueError):
        timeout_seconds = 300
    try:
        retries = min(max(int(config.get("retries", 1)), 0), 3)
    except (TypeError, ValueError):
        retries = 1
    active = db.query(UITestExecutionTask.id).filter(
        UITestExecutionTask.schedule_id == schedule.id,
        UITestExecutionTask.status.in_(["queued", "running"]),
    ).first()
    if active:
        task = UITestExecutionTask(
            scenario_id=None,
            schedule_id=schedule.id,
            script_version_id=version.id,
            environment_profile_id=profile.id,
            name=f"{schedule.name} skipped {utc_now().strftime('%Y-%m-%d %H:%M:%S')}",
            case_version_ids=[],
            trigger=trigger,
            schedule=schedule.schedule,
            runner_config={
                "timeout_seconds": timeout_seconds,
                "retries": retries,
                "execution_mode": version.execution_mode,
                "environment_revision": profile.revision,
                "notify": False,
                "recipients": [],
            },
            aggregate={"total": 0, "skipped_overlap": 1},
            status="skipped_overlap",
            notification_status="skipped",
            started_at=utc_now(),
            finished_at=utc_now(),
            created_by=schedule.created_by,
        )
        db.add(task)
        return task
    return _new_script_task(
        db,
        asset=asset,
        version=version,
        profile=profile,
        user_id=schedule.created_by,
        timeout_seconds=timeout_seconds,
        retries=retries,
        schedule=schedule,
        trigger=trigger,
    )


def advance_script_schedule(schedule: UITestSchedule) -> None:
    if not schedule.enabled:
        return
    _, next_run = _next_schedule_time(schedule.schedule, schedule.timezone)
    schedule.next_run_at = next_run


def _safe_extract_artifacts(data: bytes, root: Path) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        members = archive.getmembers()
        if len(members) > settings.UI_SCRIPT_MAX_FILES:
            raise ValueError("Script result contains too many artifacts")
        for member in members:
            if not member.isfile():
                if member.isdir():
                    continue
                raise ValueError("Script result contains an unsupported artifact type")
            # GNU tar represents files archived from a directory as ./name.
            # Strip only that conventional prefix; traversal is still rejected
            # by safe_relative after normalization.
            name = member.name[2:] if member.name.startswith("./") else member.name
            name = safe_relative(name)
            if member.size < 0 or member.size > settings.UI_SCRIPT_MAX_FILE_BYTES:
                raise ValueError("Script artifact exceeds file size limit")
            total += member.size
            if total > 128 * 1024 * 1024:
                raise ValueError("Script result exceeds artifact size limit")
            target = (root / name).resolve()
            if not target.is_relative_to(root):
                raise ValueError("Invalid script artifact path")
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("Script artifact cannot be read")
            with source, target.open("wb") as output:
                remaining = member.size
                while remaining:
                    chunk = source.read(min(65536, remaining))
                    if not chunk:
                        raise ValueError("Truncated script artifact")
                    output.write(chunk)
                    remaining -= len(chunk)
            extracted.append(target)
    return extracted


def execute_script_task(db, task_id: int) -> UITestExecutionTask:
    task = db.query(UITestExecutionTask).filter(UITestExecutionTask.id == task_id).first()
    if not task or not task.script_version_id or not task.environment_profile_id:
        raise ValueError("Script execution task not found")
    if task.finished_at:
        return task
    version = db.get(UITestScriptVersion, task.script_version_id)
    profile = db.get(UITestEnvironmentProfile, task.environment_profile_id)
    if not version or version.status != "approved" or not profile or profile.archived_at:
        raise ValueError("Script version or environment is unavailable")
    if (task.runner_config or {}).get("environment_revision") != profile.revision:
        raise ValueError("Environment changed after this task was queued; create a new task")
    run = task.case_runs[0] if task.case_runs else UITestCaseRun(task_id=task.id, case_version_id=None, status="queued")
    if run.id is None:
        db.add(run)
    task.status = run.status = "running"
    task.started_at = run.started_at = utc_now()
    run.attempts += 1
    db.commit()
    try:
        from app.services.ui_script_executor import SandboxError, execute_snapshot

        secrets = decrypt_environment(profile)
        code, artifacts, logs = execute_snapshot(
            version,
            profile=profile,
            secrets=secrets,
            timeout_seconds=(task.runner_config or {}).get("timeout_seconds", 300),
            retries=(task.runner_config or {}).get("retries", 1),
        )
        artifact_root = _artifact_root(task.id) / "script"
        files = _safe_extract_artifacts(artifacts, artifact_root)
        marker = artifact_root / "runner-version.json"
        try:
            marker_data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise SandboxError("Script runner image is outdated; rebuild it before execution") from exc
        if marker_data.get("version") != settings.UI_SCRIPT_RUNNER_CONFIG_VERSION or marker_data.get("screenshot") != "on":
            raise SandboxError("Script runner image is outdated; rebuild it before execution")
        files.remove(marker)
        log_path = artifact_root / "runner.log"
        redacted = _redact_diagnostic(logs)
        for secret in secrets.values():
            redacted = redacted.replace(secret, "[REDACTED]")
        log_path.write_text(redacted, encoding="utf-8")
        files.append(log_path)
        result_artifacts = [{"name": path.name, "path": str(path)} for path in files]
        status = "passed" if code == 0 else "failed"
        run.result = {"status": status, "artifacts": result_artifacts, "exit_code": code}
        run.status = status
        run.error_category = None if code == 0 else "test_failure"
    except (SandboxError, OSError, ValueError, tarfile.TarError) as exc:
        run.result = {"status": "infrastructure_error", "message": _redact_diagnostic(str(exc))}
        run.status = "infrastructure_error"
        run.error_category = "sandbox_or_artifact"
    run.finished_at = utc_now()
    run.duration_ms = _duration_ms(run.started_at, run.finished_at)
    task.aggregate = {"total": 1, "passed": int(run.status == "passed"), "failed": int(run.status == "failed"), "infrastructure_error": int(run.status == "infrastructure_error")}
    task.status = run.status
    task.finished_at = utc_now()
    expires_at = _task_artifact_expiry(task)
    for item in (run.result or {}).get("artifacts", []):
        path = Path(item["path"])
        _record_artifact(db, task, path, "runner_log" if path.name == "runner.log" else "script_artifact", case_run_id=run.id, expires_at=expires_at)
    summary_path, report_path = _build_report(task, expires_at=expires_at)
    task.report_path = str(report_path)
    task.report_url = f"/api/ui-test/execution-tasks/{task.id}/report"
    _record_artifact(db, task, summary_path, "summary", expires_at=expires_at)
    _record_artifact(db, task, report_path, "report", expires_at=expires_at)
    config = task.runner_config or {}
    recipients = [str(value).strip().lower() for value in (config.get("recipients") or []) if str(value).strip()]
    should_notify = bool(config.get("notify")) and bool(recipients)
    task.notification_status = "pending" if should_notify else "skipped"
    if should_notify:
        existing_outbox = db.query(UITestNotificationOutbox.id).filter(UITestNotificationOutbox.task_id == task.id).first()
        if not existing_outbox:
            db.add(UITestNotificationOutbox(task_id=task.id, recipient_hash=_sha("\n".join(sorted(recipients))), recipients=recipients))
    db.commit()
    if should_notify:
        enqueue_job(db, "ui_test.notify", {"task_id": task.id}, created_by=task.created_by, run_inline=False, dedupe_key=f"ui_test.notify:{task.id}")
    db.refresh(task)
    return task
