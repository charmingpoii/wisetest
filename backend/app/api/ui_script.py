import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.dependencies import check_permission
from app.core.time import utc_now
from app.db.models import AutomationMemory, UITestEnvironmentProfile, UITestExecutionTask, UITestScriptAsset, User
from app.db.session import get_db
from app.schemas.ui_script import EnvironmentInput, EnvironmentOut, ScriptAIChangeProposalOut, ScriptAIChangeRequest, ScriptApprovalInput, ScriptAssetOut, ScriptMemoryInput, ScriptMemoryOut, ScriptRunInput, ScriptScheduleInput, ScriptVersionOut, SourceChangesetInput, SourceInput
from app.services.automation_memory_service import create_verified_resource_memory, publish_memory, search_automation_memories
from app.services.job_service import enqueue_job
from app.services.ui_script_service import SourceConflictError, apply_source_changeset, approve_script_version, archive_script_asset, asset_for_user, create_script_execution_task, create_script_schedule, import_script, owned_query, profile_for_user, propose_ai_script_changes, read_source, save_environment, version_for_user
from app.services.ui_script_storage import storage_root

router = APIRouter(prefix="/ui-test", tags=["Playwright scripts"])


def output(item, schema):
    return {"code": 200, "data": schema.model_validate(item).model_dump(mode="json")}


def script_task_data(task: UITestExecutionTask):
    run = task.case_runs[0] if task.case_runs else None
    return {
        "id": task.id,
        "name": task.name,
        "status": task.status,
        "script_version_id": task.script_version_id,
        "execution_mode": (task.runner_config or {}).get("execution_mode", "standard"),
        "environment_profile_id": task.environment_profile_id,
        "aggregate": task.aggregate or {},
        "report_url": task.report_url,
        "notification_status": task.notification_status,
        "notify": bool((task.runner_config or {}).get("notify")),
        "recipients": list((task.runner_config or {}).get("recipients") or []),
        "started_at": task.started_at,
        "finished_at": task.finished_at,
        "created_at": task.created_at,
        "run": None if not run else {
            "status": run.status,
            "attempts": run.attempts,
            "duration_ms": run.duration_ms,
            "error_category": run.error_category,
            "result": run.result or {},
        },
    }


@router.post("/script-assets/import")
def import_asset(
    file: UploadFile = File(...), name: str = Form(...),
    entrypoint: str | None = Form(None), config_path: str | None = Form(None),
    execution_mode: str = Form("standard"),
    asset_id: int | None = Form(None),
    db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_import")),
):
    try:
        with tempfile.TemporaryDirectory(prefix="upload-", dir=storage_root()) as directory:
            upload = Path(directory) / "upload"
            total = 0
            with upload.open("wb") as target:
                while chunk := file.file.read(65536):
                    total += len(chunk)
                    if total > settings.UI_SCRIPT_MAX_UPLOAD_BYTES:
                        raise HTTPException(413, "Script upload exceeds size limit")
                    target.write(chunk)
            asset = import_script(db, user=user, upload=upload, filename=file.filename or "", name=name, entrypoint=entrypoint, config_path=config_path, execution_mode=execution_mode, asset_id=asset_id)
            return output(asset, ScriptAssetOut)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    finally:
        file.file.close()


@router.get("/script-assets")
def list_assets(skip: int = 0, limit: int = 50, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    query = owned_query(db, UITestScriptAsset, user).filter(UITestScriptAsset.archived_at.is_(None))
    total = query.count()
    items = query.options(selectinload(UITestScriptAsset.versions)).order_by(UITestScriptAsset.id.desc()).offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all()
    return {"code": 200, "data": {"total": total, "items": [ScriptAssetOut.model_validate(i).model_dump(mode="json") for i in items]}}


@router.get("/script-assets/{asset_id}")
def asset_detail(asset_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    return output(asset_for_user(db, asset_id, user), ScriptAssetOut)


@router.get("/script-assets/{asset_id}/versions/{version_id}/files")
def version_files(asset_id: int, version_id: int, path: str | None = None, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    _, version = version_for_user(db, asset_id, version_id, user)
    try:
        data = {"path": path, "source": read_source(version, path)} if path else {"items": version.file_manifest}
        return {"code": 200, "data": data}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/script-assets/{asset_id}/versions/{version_id}/source")
def save_source(asset_id: int, version_id: int, payload: SourceInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_import"))):
    asset, version = version_for_user(db, asset_id, version_id, user)
    if version.source_type != "single_spec":
        raise HTTPException(400, "Re-upload a ZIP to change a multi-file project")
    with tempfile.TemporaryDirectory(prefix="edit-", dir=storage_root()) as directory:
        upload = Path(directory) / "source"
        upload.write_text(payload.source, encoding="utf-8")
        try:
            result = import_script(db, user=user, upload=upload, filename=version.entrypoint, name=asset.name, execution_mode=version.execution_mode, asset_id=asset.id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return output(result, ScriptAssetOut)


@router.post("/script-assets/{asset_id}/versions/{version_id}/changesets")
def apply_changeset(asset_id: int, version_id: int, payload: SourceChangesetInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_import"))):
    try:
        result = apply_source_changeset(db, asset_id, version_id, payload=payload, user=user)
        return output(result, ScriptAssetOut)
    except SourceConflictError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.post("/script-assets/{asset_id}/versions/{version_id}/ai-changes")
def propose_ai_changes(asset_id: int, version_id: int, payload: ScriptAIChangeRequest, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_import"))):
    asset, version = version_for_user(db, asset_id, version_id, user)
    try:
        proposal = propose_ai_script_changes(db, asset=asset, version=version, prompt=payload.prompt)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"code": 200, "data": ScriptAIChangeProposalOut.model_validate(proposal).model_dump(mode="json")}


@router.post("/script-assets/{asset_id}/versions/{version_id}/build")
def build_version(asset_id: int, version_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_build"))):
    _, version = version_for_user(db, asset_id, version_id, user)
    if version.status in {"approved", "archived", "building"}:
        raise HTTPException(400, "This script version cannot be built in its current state")
    job = enqueue_job(
        db,
        "ui_test.script_build",
        {"asset_id": asset_id, "version_id": version_id},
        created_by=user.id,
        run_inline=False,
        dedupe_key=f"ui_test.script_build:{version_id}",
    )
    return {"code": 200, "data": {"job_id": job.id, "version_id": version_id, "status": version.status}}


@router.post("/script-assets/{asset_id}/versions/{version_id}/approval")
def approve_version(asset_id: int, version_id: int, payload: ScriptApprovalInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_approve"))):
    try:
        version = approve_script_version(db, asset_id, version_id, user=user, decision=payload.decision)
        return output(version, ScriptVersionOut)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/script-assets/{asset_id}/versions/{version_id}/execution-tasks")
def execute_version(asset_id: int, version_id: int, payload: ScriptRunInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_execute"))):
    try:
        task = create_script_execution_task(db, asset_id, version_id, payload=payload, user=user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    job = enqueue_job(
        db,
        "ui_test.script_run",
        {"task_id": task.id},
        created_by=user.id,
        run_inline=False,
        dedupe_key=f"ui_test.script_run:{task.id}",
    )
    return {"code": 200, "data": {**script_task_data(task), "job_id": job.id}}


@router.post("/script-assets/{asset_id}/versions/{version_id}/schedules")
def schedule_version(asset_id: int, version_id: int, payload: ScriptScheduleInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_execute"))):
    try:
        item = create_script_schedule(db, asset_id, version_id, payload=payload, user=user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"code": 200, "data": {
        "id": item.id,
        "name": item.name,
        "script_version_id": item.script_version_id,
        "environment_profile_id": item.environment_profile_id,
        "environment_profile_revision": item.environment_profile_revision,
        "runner_config": item.runner_config or {},
        "schedule": item.schedule,
        "timezone": item.timezone,
        "next_run_at": item.next_run_at,
        "enabled": item.enabled,
    }}


@router.get("/script-assets/{asset_id}/execution-tasks")
def script_tasks(asset_id: int, limit: int = 20, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    asset = asset_for_user(db, asset_id, user)
    version_ids = [version.id for version in asset.versions]
    items = [] if not version_ids else (
        db.query(UITestExecutionTask)
        .options(selectinload(UITestExecutionTask.case_runs))
        .filter(UITestExecutionTask.script_version_id.in_(version_ids))
        .order_by(UITestExecutionTask.id.desc())
        .limit(min(max(limit, 1), 100))
        .all()
    )
    return {"code": 200, "data": {"items": [script_task_data(item) for item in items]}}


@router.get("/script-assets/{asset_id}/execution-tasks/{task_id}")
def script_task(asset_id: int, task_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    asset_for_user(db, asset_id, user)
    task = db.query(UITestExecutionTask).filter(
        UITestExecutionTask.id == task_id,
        UITestExecutionTask.script_version_id.isnot(None),
    ).first()
    if not task:
        raise HTTPException(404, "Script execution task not found")
    _, version = version_for_user(db, asset_id, task.script_version_id, user)
    if version.id != task.script_version_id:
        raise HTTPException(404, "Script execution task not found")
    return {"code": 200, "data": script_task_data(task)}


@router.post("/script-assets/{asset_id}/execution-tasks/{task_id}/memory")
def save_script_memory(asset_id: int, task_id: int, payload: ScriptMemoryInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_execute"))):
    asset = asset_for_user(db, asset_id, user)
    task = db.query(UITestExecutionTask).filter(
        UITestExecutionTask.id == task_id,
        UITestExecutionTask.script_version_id.isnot(None),
    ).first()
    if not task:
        raise HTTPException(404, "Script execution task not found")
    _, version = version_for_user(db, asset_id, task.script_version_id, user)
    validation = version.validation_results or {}
    static_validation = {
        "status": "passed" if validation.get("import") == "passed" and validation.get("build") == "passed" and version.status == "approved" else "failed",
        "import": validation.get("import"),
        "build": validation.get("build"),
        "review": version.status,
    }
    try:
        memory = create_verified_resource_memory(
            db,
            automation_type="ui",
            resource_type="ui_script_asset",
            resource_id=asset.id,
            source_version_id=version.id,
            execution=task,
            user=user,
            problem=payload.problem,
            strategy=payload.strategy,
            static_validation=static_validation,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"code": 200, "message": "Verified UI experience saved", "data": ScriptMemoryOut.model_validate(memory).model_dump(mode="json")}


@router.get("/script-assets/{asset_id}/memories")
def list_script_memories(asset_id: int, query: str = "", db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_view"))):
    asset_for_user(db, asset_id, user)
    items = search_automation_memories(
        db,
        automation_type="ui",
        resource_type="ui_script_asset",
        resource_id=asset_id,
        query=query,
        limit=20,
    )
    return {"code": 200, "data": {"items": [ScriptMemoryOut.model_validate(item).model_dump(mode="json") for item in items]}}


@router.post("/script-assets/{asset_id}/memories/{memory_id}/publish")
def publish_script_memory(asset_id: int, memory_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("automation_memory:publish"))):
    asset_for_user(db, asset_id, user)
    memory = db.query(AutomationMemory).filter(
        AutomationMemory.id == memory_id,
        AutomationMemory.resource_type == "ui_script_asset",
        AutomationMemory.resource_id == asset_id,
    ).first()
    if not memory:
        raise HTTPException(404, "Automation memory not found")
    memory = publish_memory(db, memory, user=user)
    return {"code": 200, "message": "Experience published to the team", "data": ScriptMemoryOut.model_validate(memory).model_dump(mode="json")}


@router.delete("/script-assets/{asset_id}")
def archive_asset(asset_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:script_import"))):
    return output(archive_script_asset(db, asset_id, user=user), ScriptAssetOut)


@router.get("/environments")
def environments(db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:environment_manage", "ui_test:script_execute"))):
    items = owned_query(db, UITestEnvironmentProfile, user).filter(UITestEnvironmentProfile.archived_at.is_(None)).order_by(UITestEnvironmentProfile.id.desc()).all()
    return {"code": 200, "data": {"items": [EnvironmentOut.model_validate(i).model_dump(mode="json") for i in items]}}


@router.post("/environments")
def create_environment(payload: EnvironmentInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:environment_manage"))):
    try:
        return output(save_environment(db, payload, user), EnvironmentOut)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/environments/{profile_id}")
def update_environment(profile_id: int, payload: EnvironmentInput, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:environment_manage"))):
    try:
        return output(save_environment(db, payload, user, profile_id), EnvironmentOut)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/environments/{profile_id}")
def archive_environment(profile_id: int, db: Session = Depends(get_db), user: User = Depends(check_permission("ui_test:environment_manage"))):
    profile = profile_for_user(db, profile_id, user)
    profile.archived_at = utc_now()
    db.commit()
    return output(profile, EnvironmentOut)
