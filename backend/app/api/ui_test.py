import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.dependencies import check_permission
from app.db.models import (
    UITestArtifact,
    UITestCase,
    UITestCaseVersion,
    UITestExecutionTask,
    UITestScenario,
    UITestSchedule,
    User,
)
from app.db.session import get_db
from app.schemas.ui_test import (
    UIBaselineApproveRequest,
    UIBaselineOut,
    UIBatchApproveRequest,
    UICaseApproveRequest,
    UICaseOut,
    UIGenerationRequest,
    UIExecutionCreate,
    UIExecutionOut,
    UIScheduleCreate,
    UIScheduleOut,
    UIScheduleUpdate,
    UIScenarioCreate,
    UIScenarioOut,
    UIScenarioUpdate,
    UIVersionUpdate,
    UIVersionOut,
)
from app.services.job_service import enqueue_job
from app.services.ui_test_service import (
    archive_schedule,
    archive_scenario,
    approve_baseline,
    approve_baseline_candidate,
    approve_version,
    create_execution_task,
    create_scenario,
    create_schedule,
    public_execution_result,
    run_schedule_now,
    signed_expiry_within_artifact,
    update_case_version,
    update_scenario,
    update_schedule,
    verify_signed_resource,
)


router = APIRouter(prefix="/ui-test", tags=["UI 测试"])


def _scenario_query(db: Session):
    return db.query(UITestScenario).options(
        selectinload(UITestScenario.cases).selectinload(UITestCase.versions).selectinload(UITestCaseVersion.checkpoints),
        selectinload(UITestScenario.cases).selectinload(UITestCase.versions).selectinload(UITestCaseVersion.baselines),
    )


def _version_query(db: Session):
    return db.query(UITestCaseVersion).options(
        selectinload(UITestCaseVersion.checkpoints),
        selectinload(UITestCaseVersion.baselines),
    )


def _task_query(db: Session):
    return db.query(UITestExecutionTask).options(
        selectinload(UITestExecutionTask.case_runs),
        selectinload(UITestExecutionTask.scenario),
    )


def _task_data(task: UITestExecutionTask) -> dict:
    data = UIExecutionOut.model_validate(task).model_dump()
    data["report_path"] = None
    for case_run in data["case_runs"]:
        case_run["result"] = public_execution_result(task.id, case_run["result"])
    return data


def _schedule_data(db: Session, item: UITestSchedule) -> dict:
    data = UIScheduleOut.model_validate(item).model_dump()
    last_task = (
        db.query(UITestExecutionTask)
        .filter(UITestExecutionTask.schedule_id == item.id)
        .order_by(UITestExecutionTask.created_at.desc())
        .first()
    )
    if last_task:
        data["last_task"] = {
            "id": last_task.id,
            "name": last_task.name,
            "status": last_task.status,
            "notification_status": last_task.notification_status,
            "created_at": last_task.created_at,
            "finished_at": last_task.finished_at,
        }
    return data


def _require_signed_artifact(
    db: Session,
    *,
    task_id: int,
    stored_path: str,
    resource: str,
    expires: int,
    signature: str,
) -> UITestArtifact:
    artifact = db.query(UITestArtifact).filter(
        UITestArtifact.task_id == task_id,
        UITestArtifact.path == stored_path,
    ).first()
    if (
        not artifact
        or not verify_signed_resource(task_id, resource, expires, signature)
        or not signed_expiry_within_artifact(expires, artifact.expires_at)
    ):
        raise HTTPException(status_code=403, detail="Invalid or expired UI artifact link")
    return artifact


@router.post("/scenarios")
def create_ui_scenario(
    payload: UIScenarioCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:create")),
):
    try:
        scenario = create_scenario(db, payload=payload, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "data": UIScenarioOut.model_validate(scenario).model_dump()}


@router.get("/scenarios")
def list_ui_scenarios(
    skip: int = 0,
    limit: int = 50,
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    query = _scenario_query(db)
    if not include_archived:
        query = query.filter(UITestScenario.archived_at.is_(None))
    query = query.order_by(UITestScenario.created_at.desc())
    total = query.count()
    items = query.offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all()
    return {
        "code": 200,
        "data": {"total": total, "items": [UIScenarioOut.model_validate(item).model_dump() for item in items]},
    }


@router.patch("/scenarios/{scenario_id}")
def update_ui_scenario(
    scenario_id: int,
    payload: UIScenarioUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:create")),
):
    try:
        scenario = update_scenario(db, scenario_id, payload=payload)
    except ValueError as exc:
        status_code = 404 if str(exc) == "UI test scenario not found" else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    scenario = _scenario_query(db).filter(UITestScenario.id == scenario.id).one()
    return {"code": 200, "data": UIScenarioOut.model_validate(scenario).model_dump()}


@router.delete("/scenarios/{scenario_id}")
def archive_ui_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:approve")),
):
    try:
        scenario = archive_scenario(db, scenario_id, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    scenario = _scenario_query(db).filter(UITestScenario.id == scenario.id).one()
    return {"code": 200, "data": UIScenarioOut.model_validate(scenario).model_dump()}


@router.get("/scenarios/{scenario_id}")
def get_ui_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    scenario = _scenario_query(db).filter(UITestScenario.id == scenario_id).first()
    if not scenario:
        raise HTTPException(status_code=404, detail="UI test scenario not found")
    return {"code": 200, "data": UIScenarioOut.model_validate(scenario).model_dump()}


@router.post("/scenarios/{scenario_id}/generations")
def generate_ui_scenario(
    scenario_id: int,
    payload: UIGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:generate")),
):
    scenario = db.query(UITestScenario).filter(UITestScenario.id == scenario_id).first()
    if not scenario:
        raise HTTPException(status_code=404, detail="UI test scenario not found")
    if scenario.archived_at is not None:
        raise HTTPException(status_code=400, detail="Archived UI test scenarios cannot generate cases")
    job = enqueue_job(
        db,
        "ui_test.generate",
        {"scenario_id": scenario_id, "generator": payload.generator, "model": payload.model},
        created_by=current_user.id,
        dedupe_key=f"ui_test.generate:{scenario_id}",
    )
    return {"code": 200, "data": {"job_id": job.id, "scenario_id": scenario_id, "status": scenario.status}}


@router.get("/scenarios/{scenario_id}/cases")
def list_ui_cases(
    scenario_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    if not db.query(UITestScenario.id).filter(UITestScenario.id == scenario_id).first():
        raise HTTPException(status_code=404, detail="UI test scenario not found")
    cases = (
        db.query(UITestCase)
        .options(selectinload(UITestCase.versions).selectinload(UITestCaseVersion.checkpoints), selectinload(UITestCase.versions).selectinload(UITestCaseVersion.baselines))
        .filter(UITestCase.scenario_id == scenario_id)
        .order_by(UITestCase.ordinal.asc(), UITestCase.id.asc())
        .all()
    )
    return {"code": 200, "data": {"total": len(cases), "items": [UICaseOut.model_validate(item).model_dump() for item in cases]}}


@router.post("/cases/{case_id}/versions/{version_id}/approve")
def approve_ui_case_version(
    case_id: int,
    version_id: int,
    payload: UICaseApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:approve")),
):
    try:
        version = approve_version(db, case_id, version_id, user_id=current_user.id, decision=payload.decision)
    except ValueError as exc:
        status_code = 404 if str(exc) == "UI test case version not found" else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return {"code": 200, "data": UIVersionOut.model_validate(version).model_dump()}


@router.patch("/cases/{case_id}/versions/{version_id}")
def update_ui_case_version(
    case_id: int,
    version_id: int,
    payload: UIVersionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:create")),
):
    try:
        version = update_case_version(
            db,
            case_id,
            version_id,
            manifest=payload.manifest,
            user_id=current_user.id,
        )
    except ValueError as exc:
        message = str(exc)
        status_code = 404 if message == "UI test case version not found" else 400
        raise HTTPException(status_code=status_code, detail=message) from exc
    return {"code": 200, "data": UIVersionOut.model_validate(version).model_dump()}


@router.post("/scenarios/{scenario_id}/approve")
def batch_approve_ui_cases(
    scenario_id: int,
    payload: UIBatchApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:approve")),
):
    scenario = db.query(UITestScenario).filter(UITestScenario.id == scenario_id).first()
    if not scenario:
        raise HTTPException(status_code=404, detail="UI test scenario not found")
    if scenario.archived_at is not None:
        raise HTTPException(status_code=400, detail="Archived UI test scenarios cannot be approved")
    versions = _version_query(db).join(UITestCase).filter(UITestCase.scenario_id == scenario_id, UITestCaseVersion.id.in_(payload.case_version_ids)).all()
    if len(versions) != len(set(payload.case_version_ids)):
        raise HTTPException(status_code=400, detail="case_version_ids must belong to the scenario")
    if any(version.case.scenario_revision != scenario.revision for version in versions):
        raise HTTPException(status_code=400, detail="Only versions from the current scenario revision can be approved")
    for version in versions:
        approve_version(db, version.case_id, version.id, user_id=current_user.id, decision="approved")
    return {"code": 200, "data": {"approved": [version.id for version in versions]}}


@router.post("/cases/{case_id}/versions/{version_id}/baselines/{checkpoint_id}/approve")
def approve_ui_baseline(
    case_id: int,
    version_id: int,
    checkpoint_id: int,
    payload: UIBaselineApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:approve")),
):
    try:
        baseline = approve_baseline(db, case_id, version_id, checkpoint_id, user_id=current_user.id, payload=payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "data": UIBaselineOut.model_validate(baseline).model_dump()}


@router.post("/execution-tasks")
def create_ui_execution_task(
    payload: UIExecutionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:execute")),
):
    try:
        task = create_execution_task(db, payload=payload, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job = enqueue_job(
        db,
        "ui_test.run",
        {"task_id": task.id},
        created_by=current_user.id,
        dedupe_key=f"ui_test.run:{task.id}",
    )
    return {"code": 200, "data": {**_task_data(task), "job_id": job.id}}


@router.get("/execution-tasks")
def list_ui_execution_tasks(
    skip: int = 0, limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:view")),
):
    from app.services.ui_script_service import owned_query
    query = owned_query(db, UITestExecutionTask, current_user)
    items = query.options(selectinload(UITestExecutionTask.case_runs)).order_by(
        UITestExecutionTask.created_at.desc(), UITestExecutionTask.id.desc()
    ).offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all()
    return {"code": 200, "data": {"total": query.count(), "items": [_task_data(item) for item in items]}}


@router.get("/execution-tasks/{task_id}")
def get_ui_execution_task(
    task_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    task = _task_query(db).filter(UITestExecutionTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="UI execution task not found")
    return {"code": 200, "data": _task_data(task)}


@router.post("/execution-tasks/{task_id}/case-runs/{case_run_id}/baselines/{checkpoint_id}/approve")
def approve_ui_baseline_candidate(
    task_id: int,
    case_run_id: int,
    checkpoint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:approve")),
):
    try:
        baseline = approve_baseline_candidate(
            db,
            task_id,
            case_run_id,
            checkpoint_id,
            user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "data": UIBaselineOut.model_validate(baseline).model_dump()}


@router.get("/execution-tasks/{task_id}/report")
def get_ui_execution_report(
    task_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    task = db.query(UITestExecutionTask).filter(UITestExecutionTask.id == task_id).first()
    if not task or not task.report_path:
        raise HTTPException(status_code=404, detail="UI execution report not found")
    path = Path(task.report_path).resolve()
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    if upload_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="UI execution report not found")
    return FileResponse(path, media_type="text/html", filename=f"ui-test-task-{task_id}.html")


@router.get("/execution-tasks/{task_id}/artifacts/{artifact_path:path}")
def get_ui_artifact(
    task_id: int,
    artifact_path: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    task = db.query(UITestExecutionTask).filter(UITestExecutionTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="UI execution task not found")
    root = Path(settings.UPLOAD_DIR).resolve() / "ui-tests" / f"task-{task_id}"
    path = (root / artifact_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="UI artifact not found")
    return FileResponse(path)


@router.get("/public/execution-tasks/{task_id}/report")
def get_public_ui_execution_report(
    task_id: int,
    expires: int,
    signature: str,
    db: Session = Depends(get_db),
):
    stored_path = f"ui-tests/task-{task_id}/report.html"
    _require_signed_artifact(
        db,
        task_id=task_id,
        stored_path=stored_path,
        resource="report",
        expires=expires,
        signature=signature,
    )
    path = (Path(settings.UPLOAD_DIR).resolve() / stored_path).resolve()
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    if upload_root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="UI execution report not found")
    return FileResponse(
        path,
        media_type="text/html",
        headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/public/execution-tasks/{task_id}/artifacts/{artifact_path:path}")
def get_public_ui_artifact(
    task_id: int,
    artifact_path: str,
    expires: int,
    signature: str,
    db: Session = Depends(get_db),
):
    root = Path(settings.UPLOAD_DIR).resolve() / "ui-tests" / f"task-{task_id}"
    path = (root / artifact_path).resolve()
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="UI artifact not found") from exc
    stored_path = f"ui-tests/task-{task_id}/{relative}"
    _require_signed_artifact(
        db,
        task_id=task_id,
        stored_path=stored_path,
        resource=f"artifact/{relative}",
        expires=expires,
        signature=signature,
    )
    if not path.is_file():
        raise HTTPException(status_code=404, detail="UI artifact not found")
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/schedules")
def create_ui_schedule(
    payload: UIScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:execute")),
):
    try:
        schedule = create_schedule(db, payload=payload, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "data": _schedule_data(db, schedule)}


@router.get("/schedules")
def list_ui_schedules(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:view")),
):
    query = db.query(UITestSchedule)
    if not include_archived:
        query = query.filter(UITestSchedule.archived_at.is_(None))
    items = query.order_by(UITestSchedule.created_at.desc()).all()
    return {"code": 200, "data": {"total": len(items), "items": [_schedule_data(db, item) for item in items]}}


@router.patch("/schedules/{schedule_id}")
def update_ui_schedule(
    schedule_id: int,
    payload: UIScheduleUpdate | None = None,
    enabled: bool | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("ui_test:execute")),
):
    if payload is None:
        payload = UIScheduleUpdate(enabled=enabled)
    elif enabled is not None and "enabled" not in payload.model_fields_set:
        payload.enabled = enabled
        payload.__pydantic_fields_set__.add("enabled")
    try:
        item = update_schedule(db, schedule_id, payload=payload)
    except ValueError as exc:
        status_code = 404 if str(exc) == "UI schedule not found" else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return {"code": 200, "data": _schedule_data(db, item)}


@router.post("/schedules/{schedule_id}/run")
def run_ui_schedule_now(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:execute")),
):
    try:
        task = run_schedule_now(db, schedule_id, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Imported scripts execute on the isolated script worker; generated
    # scenarios continue to use the legacy UI worker.
    task_type = "ui_test.script_run" if task.script_version_id else "ui_test.run"
    job_id = None
    if task.status == "queued":
        job = enqueue_job(
            db,
            task_type,
            {"task_id": task.id},
            created_by=current_user.id,
            run_inline=False,
            dedupe_key=f"{task_type}:{task.id}",
        )
        job_id = job.id
    return {"code": 200, "data": {**_task_data(task), "job_id": job_id}}


@router.delete("/schedules/{schedule_id}")
def archive_ui_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("ui_test:execute")),
):
    try:
        item = archive_schedule(db, schedule_id, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"code": 200, "data": _schedule_data(db, item)}
