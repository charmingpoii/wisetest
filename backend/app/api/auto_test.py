import os
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

import io
import json

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.dependencies import check_permission
from app.core.files import resolve_managed_file
from app.core.uploads import save_managed_upload
from app.db.models import (
    AutoTestGenerationVersion,
    AutoTestExecution,
    AutoTestSchedule,
    AutomationMemory,
    AutoTestProject,
    TestCaseRuleTemplate,
    TestCaseSkill,
    User,
)
from app.db.session import get_db
from app.schemas.auto_test import (
    AutoTestProjectList,
    AutoTestProjectOut,
    AIChangeProposalOut,
    AIChangeRequest,
    AutomationMemoryInput,
    AutomationMemoryOut,
    AutoTestScheduleCreate,
    AutoTestScheduleOut,
    AutoTestScheduleUpdate,
    CreateGenerationRequest,
    FilePreviewOut,
    GenerationVersionOut,
    RegenerateRequest,
    ScriptChangesetRequest,
    ScriptExecutionOut,
    ScriptExecutionRequest,
    VersionList,
)
from app.services.api_spec_parser import ApiSpecError, parse_api_document
from app.services.audit_service import log_audit
from app.services.automation_mcp import AutomationMCP, MCPError
from app.services.auto_test_service import (
    archive_auto_test_schedule,
    create_auto_test_schedule,
    create_scheduled_auto_test_execution,
    delete_project,
    load_version_files,
    materialize_pytest_version,
    propose_ai_file_changes,
    source_hash as calculate_source_hash,
    update_auto_test_schedule,
)
from app.services.auto_test_storage import read_pytest_upload, validate_pytest_files
from app.services.automation_memory_service import create_verified_memory, publish_memory, search_automation_memories
from app.services.job_service import enqueue_job
from app.services.skill_service import can_access_skill
from app.services.ui_script_storage import safe_relative
from app.services.ui_script_service import profile_for_user


router = APIRouter(prefix="/auto-test/projects", tags=["接口测试脚本"])


@router.get("/executions")
def list_script_executions(
    skip: int = 0, limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:view")),
):
    from app.services.ui_script_service import owned_query
    query = owned_query(db, AutoTestExecution, current_user)
    items = query.order_by(AutoTestExecution.created_at.desc(), AutoTestExecution.id.desc()).offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all()
    return {"code": 200, "data": {"total": query.count(), "items": [ScriptExecutionOut.model_validate(item).model_dump() for item in items]}}


ALLOWED_DOCUMENT_EXTENSIONS = {".json", ".yaml", ".yml"}


def _latest_version(db: Session, project: AutoTestProject) -> AutoTestGenerationVersion | None:
    if not project.latest_version_id:
        return None
    return (
        db.query(AutoTestGenerationVersion)
        .filter(AutoTestGenerationVersion.id == project.latest_version_id)
        .first()
    )


def _project_out(db: Session, project: AutoTestProject, *, include_operations: bool) -> AutoTestProjectOut:
    latest = _latest_version(db, project)
    normalized = project.normalized_spec or {}
    validation_status = None
    if latest and latest.validation_results:
        validation_status = latest.validation_results.get("status")
    return AutoTestProjectOut(
        id=project.id,
        name=project.name,
        document_type=project.document_type,
        source_name=project.source_name,
        source_size=project.source_size,
        operation_count=project.operation_count,
        parse_warnings=project.parse_warnings or [],
        auth_schemes=project.auth_schemes or [],
        operations=normalized.get("operations", []) if include_operations else [],
        latest_version_id=project.latest_version_id,
        latest_version_number=latest.version_number if latest else None,
        latest_status=latest.status if latest else None,
        latest_validation_status=validation_status,
        created_by=project.created_by,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _get_project(db: Session, project_id: int) -> AutoTestProject:
    project = db.query(AutoTestProject).filter(AutoTestProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="脚本项目不存在")
    return project


def _get_version(db: Session, project_id: int, version_id: int) -> AutoTestGenerationVersion:
    version = (
        db.query(AutoTestGenerationVersion)
        .filter(
            AutoTestGenerationVersion.id == version_id,
            AutoTestGenerationVersion.project_id == project_id,
        )
        .first()
    )
    if not version:
        raise HTTPException(status_code=404, detail="生成版本不存在")
    return version


def _schedule_data(db: Session, item: AutoTestSchedule) -> dict:
    project = db.get(AutoTestProject, item.project_id)
    version = db.get(AutoTestGenerationVersion, item.version_id)
    from app.db.models import UITestEnvironmentProfile

    environment = db.get(UITestEnvironmentProfile, item.environment_profile_id)
    last_execution = (
        db.query(AutoTestExecution)
        .filter(AutoTestExecution.schedule_id == item.id)
        .order_by(AutoTestExecution.created_at.desc())
        .first()
    )
    return {
        **AutoTestScheduleOut.model_validate(item).model_dump(),
        "project_name": project.name if project else None,
        "version_number": version.version_number if version else None,
        "environment_name": environment.name if environment else None,
        "last_execution": ScriptExecutionOut.model_validate(last_execution).model_dump() if last_execution else None,
    }


def _snapshot_assets(
    db: Session,
    user: User,
    rule_template_id: int,
    skill_ids: list[int],
) -> tuple[TestCaseRuleTemplate, list[TestCaseSkill]]:
    rule = (
        db.query(TestCaseRuleTemplate)
        .filter(TestCaseRuleTemplate.id == rule_template_id, TestCaseRuleTemplate.is_active == True)
        .first()
    )
    if not rule or rule.purpose not in {"api_automation", "both"}:
        raise HTTPException(status_code=400, detail="规则不存在、已停用或不适用于接口自动化")
    if rule.visibility == "private" and rule.created_by != user.id and not user.is_superuser:
        raise HTTPException(status_code=403, detail="无权使用所选规则")

    unique_ids = list(dict.fromkeys(skill_ids))
    skills = (
        db.query(TestCaseSkill)
        .filter(TestCaseSkill.id.in_(unique_ids), TestCaseSkill.is_active == True)
        .all()
        if unique_ids
        else []
    )
    by_id = {skill.id: skill for skill in skills}
    for skill_id in unique_ids:
        skill = by_id.get(skill_id)
        if (
            not skill
            or skill.purpose not in {"api_automation", "both"}
            or not can_access_skill(db, skill, user)
        ):
            raise HTTPException(status_code=400, detail="包含不存在、已停用、不适用或无权使用的测试技能")
    return rule, [by_id[item] for item in unique_ids]


def _create_version(
    db: Session,
    project: AutoTestProject,
    user: User,
    body: CreateGenerationRequest,
    *,
    regenerate_operation_keys: list[str] | None = None,
) -> AutoTestGenerationVersion:
    available = {item["operation_key"] for item in (project.normalized_spec or {}).get("operations", [])}
    if not set(body.selected_operation_keys).issubset(available):
        raise HTTPException(status_code=400, detail="接口选择包含不存在的 operation_key")
    rule, skills = _snapshot_assets(db, user, body.rule_template_id, body.skill_ids)
    latest_number = (
        db.query(AutoTestGenerationVersion.version_number)
        .filter(AutoTestGenerationVersion.project_id == project.id)
        .order_by(AutoTestGenerationVersion.version_number.desc())
        .first()
    )
    memory_query = " ".join([body.supplement or "", *body.selected_operation_keys])
    memories = search_automation_memories(
        db,
        automation_type="api",
        resource_type="auto_test_project",
        resource_id=project.id,
        query=memory_query,
    )
    version = AutoTestGenerationVersion(
        project_id=project.id,
        version_number=(latest_number[0] if latest_number else 0) + 1,
        status="pending",
        selected_operation_keys=body.selected_operation_keys,
        regenerate_operation_keys=regenerate_operation_keys or body.selected_operation_keys,
        client_type=body.client_type,
        auth_config=body.auth_config.model_dump(exclude_none=True),
        rule_template_id=rule.id,
        rule_snapshot={
            "id": rule.id,
            "name": rule.name,
            "purpose": rule.purpose,
            "content": rule.content or "",
        },
        skill_ids=[skill.id for skill in skills],
        skill_snapshots=[
            {
                "id": skill.id,
                "name": skill.name,
                "purpose": skill.purpose,
                "category": skill.category,
                "content": skill.content,
            }
            for skill in skills
        ] + [
            {
                "id": -memory.id,
                "name": f"Verified experience #{memory.id}",
                "purpose": "api_automation",
                "category": "automation_memory",
                "content": f"Previously verified problem: {memory.problem}\nVerified strategy: {memory.strategy}",
                "scope": memory.scope,
            }
            for memory in memories
        ],
        supplement=body.supplement,
        base_version_id=body.base_version_id,
        operation_count=len(body.selected_operation_keys),
        created_by=user.id,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    project.latest_version_id = version.id
    db.commit()
    return version


def _import_api_project(request, *, file, filename, name, db, current_user):
    try:
        original_name, _, path, size = save_managed_upload(
            file,
            filename,
            allowed_extensions=ALLOWED_DOCUMENT_EXTENSIONS,
            max_size=settings.AUTO_TEST_MAX_SPEC_SIZE,
            prefix="api_spec_",
        )
        parsed = parse_api_document(path)
        operation_count = len(parsed["operations"])
        if operation_count > settings.AUTO_TEST_MAX_OPERATIONS:
            raise ApiSpecError(f"接口数量 {operation_count} 超过上限 {settings.AUTO_TEST_MAX_OPERATIONS}")
    except (ValueError, ApiSpecError) as exc:
        if "path" in locals():
            Path(path).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError as exc:
        if "path" in locals():
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass
        raise HTTPException(status_code=503, detail="上传存储当前不可写，请检查容器卷权限") from exc

    project = AutoTestProject(
        name=name.strip(),
        document_type=parsed["document_type"],
        source_name=original_name,
        source_path=path,
        source_size=size,
        normalized_spec=parsed,
        parse_warnings=parsed["warnings"],
        auth_schemes=parsed["auth_schemes"],
        operation_count=operation_count,
        created_by=current_user.id,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    log_audit(
        db,
        current_user,
        "create",
        "auto_test_project",
        resource_id=project.id,
        resource_name=project.name,
        detail={"document_type": project.document_type, "operation_count": operation_count},
        request=request,
    )
    return {"code": 200, "message": "接口文档解析完成", "data": _project_out(db, project, include_operations=True).model_dump()}


@router.post("")
def upload_and_parse_project(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(..., min_length=1, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:create")),
):
    return _import_api_project(request, file=file.file, filename=file.filename, name=name, db=db, current_user=current_user)


class PostmanImport(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    collection_uid: str = Field(pattern=r"^[0-9]+-[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$", max_length=65)


@router.post("/import-postman")
def import_postman_project(
    payload: PostmanImport, request: Request, db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:create")),
):
    if not current_user.is_superuser:
        raise HTTPException(403, "Postman 工作区导入仅向管理员开放")
    allowed = {entry.strip() for entry in settings.AUTOMATION_POSTMAN_COLLECTION_UIDS.split(",")}
    if not settings.AUTOMATION_POSTMAN_API_KEY:
        raise HTTPException(409, "服务端尚未配置 Postman 凭据")
    if payload.collection_uid not in allowed:
        raise HTTPException(403, "该 Postman Collection 不在部署允许列表中")
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        mcp = AutomationMCP(client, "https://mcp.postman.com/minimal", settings.AUTOMATION_POSTMAN_API_KEY)
        try:
            mcp.initialize()
            collection = mcp.get_postman_collection(payload.collection_uid)
        except (httpx.HTTPError, MCPError, ValueError, RecursionError):
            raise HTTPException(502, "Postman Collection 获取失败，请检查 ID、格式和凭据权限") from None
        finally:
            mcp.close()
    return _import_api_project(
        request, file=io.BytesIO(json.dumps(collection, ensure_ascii=False).encode("utf-8")),
        filename="postman-collection.json", name=payload.name, db=db, current_user=current_user,
    )


@router.post("/import-scripts")
def import_pytest_project(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(..., min_length=1, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:create")),
):
    upload_path = None
    try:
        upload_root = Path(settings.UPLOAD_DIR).resolve()
        upload_root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix="pytest-upload-", suffix=".tmp", dir=upload_root, delete=False) as target:
            upload_path = Path(target.name)
            total = 0
            while chunk := file.file.read(65536):
                total += len(chunk)
                if total > 20 * 1024 * 1024:
                    raise ValueError("Upload exceeds 20 MiB")
                target.write(chunk)
        files = read_pytest_upload(upload_path, file.filename or "")
        project = AutoTestProject(
            name=name.strip(),
            document_type="pytest",
            source_name=file.filename or "pytest-project",
            source_path="",
            source_size=total,
            normalized_spec={"operations": []},
            parse_warnings=[],
            auth_schemes=[],
            operation_count=0,
            created_by=current_user.id,
        )
        db.add(project)
        db.flush()
        version = AutoTestGenerationVersion(
            project_id=project.id,
            version_number=1,
            status="pending",
            selected_operation_keys=[],
            regenerate_operation_keys=[],
            client_type="httpx",
            auth_config={},
            rule_snapshot=None,
            skill_ids=[],
            skill_snapshots=[],
            operation_count=0,
            created_by=current_user.id,
        )
        db.add(version)
        db.flush()
        materialize_pytest_version(db, version, files, origin="imported")
        project.source_path = version.artifact_path
        db.commit()
        log_audit(
            db,
            current_user,
            "create",
            "auto_test_project",
            resource_id=project.id,
            resource_name=project.name,
            detail={"document_type": "pytest", "version_id": version.id},
            request=request,
        )
        return {"code": 200, "message": "Pytest script project imported", "data": _project_out(db, project, include_operations=True).model_dump()}
    except (ValueError, OSError) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        file.file.close()
        if upload_path:
            upload_path.unlink(missing_ok=True)


@router.get("")
def list_projects(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    query = db.query(AutoTestProject).order_by(AutoTestProject.created_at.desc())
    total = query.count()
    projects = query.offset(max(skip, 0)).limit(min(max(limit, 1), 100)).all()
    data = AutoTestProjectList(total=total, items=[_project_out(db, item, include_operations=False) for item in projects])
    return {"code": 200, "data": data.model_dump()}


@router.get("/generation-options")
def generation_options(
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:create", "auto_test:generate")),
):
    rules = (
        db.query(TestCaseRuleTemplate)
        .filter(
            TestCaseRuleTemplate.is_active == True,
            TestCaseRuleTemplate.purpose.in_(["api_automation", "both"]),
        )
        .order_by(TestCaseRuleTemplate.name.asc())
        .all()
    )
    visible_rules = [
        rule
        for rule in rules
        if current_user.is_superuser
        or rule.visibility in {"public", "system"}
        or (rule.visibility == "private" and rule.created_by == current_user.id)
    ]
    skills = (
        db.query(TestCaseSkill)
        .filter(
            TestCaseSkill.is_active == True,
            TestCaseSkill.purpose.in_(["api_automation", "both"]),
        )
        .order_by(TestCaseSkill.category.asc(), TestCaseSkill.name.asc())
        .all()
    )
    visible_skills = [skill for skill in skills if can_access_skill(db, skill, current_user)]
    return {
        "code": 200,
        "data": {
            "limits": {
                "max_operations": settings.AUTO_TEST_MAX_OPERATIONS,
                "max_spec_size": settings.AUTO_TEST_MAX_SPEC_SIZE,
                "ai_batch_size": settings.AUTO_TEST_AI_BATCH_SIZE,
                "max_versions": settings.AUTO_TEST_MAX_VERSIONS,
            },
            "rules": [
                {"id": item.id, "name": item.name, "description": item.description, "purpose": item.purpose}
                for item in visible_rules
            ],
            "skills": [
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "category": item.category,
                    "purpose": item.purpose,
                }
                for item in visible_skills
            ],
        },
    }


@router.get("/schedules")
def list_auto_test_schedules(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    query = db.query(AutoTestSchedule)
    if not include_archived:
        query = query.filter(AutoTestSchedule.archived_at.is_(None))
    items = query.order_by(AutoTestSchedule.created_at.desc()).all()
    return {"code": 200, "data": {"total": len(items), "items": [_schedule_data(db, item) for item in items]}}


@router.post("/schedules")
def create_schedule(
    body: AutoTestScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    profile_for_user(db, body.environment_profile_id, current_user)
    try:
        item = create_auto_test_schedule(db, payload=body, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "message": "API test schedule created", "data": _schedule_data(db, item)}


@router.patch("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: int,
    body: AutoTestScheduleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    if body.environment_profile_id is not None:
        profile_for_user(db, body.environment_profile_id, current_user)
    try:
        item = update_auto_test_schedule(db, schedule_id, payload=body)
    except ValueError as exc:
        status_code = 404 if str(exc) == "API test schedule not found" else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return {"code": 200, "message": "API test schedule updated", "data": _schedule_data(db, item)}


@router.post("/schedules/{schedule_id}/run")
def run_schedule(
    request: Request,
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    schedule = db.get(AutoTestSchedule, schedule_id)
    if not schedule or schedule.archived_at:
        raise HTTPException(status_code=404, detail="API test schedule not found")
    profile_for_user(db, schedule.environment_profile_id, current_user)
    try:
        execution = create_scheduled_auto_test_execution(db, schedule, created_by=current_user.id)
        db.commit()
        db.refresh(execution)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job = enqueue_job(
        db,
        "auto_test.execute_project",
        {"execution_id": execution.id},
        created_by=current_user.id,
        max_attempts=1,
        run_inline=False,
        dedupe_key=f"auto_test.execute_project:{execution.id}",
    )
    log_audit(
        db,
        current_user,
        "execute",
        "auto_test_schedule",
        resource_id=schedule.id,
        resource_name=schedule.name,
        detail={"execution_id": execution.id},
        request=request,
    )
    return {"code": 200, "message": "Scheduled API test queued", "data": {**ScriptExecutionOut.model_validate(execution).model_dump(), "job_id": job.id}}


@router.delete("/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    try:
        item = archive_auto_test_schedule(db, schedule_id, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"code": 200, "message": "API test schedule archived", "data": _schedule_data(db, item)}


@router.get("/{project_id}")
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    return {"code": 200, "data": _project_out(db, _get_project(db, project_id), include_operations=True).model_dump()}


@router.delete("/{project_id}")
def remove_project(
    request: Request,
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:delete")),
):
    project = _get_project(db, project_id)
    name = project.name
    delete_project(db, project)
    log_audit(db, current_user, "delete", "auto_test_project", resource_id=project_id, resource_name=name, request=request)
    return {"code": 200, "message": "项目已删除"}


@router.post("/{project_id}/versions")
def submit_generation(
    request: Request,
    project_id: int,
    body: CreateGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:generate")),
):
    project = _get_project(db, project_id)
    version = _create_version(db, project, current_user, body)
    enqueue_job(
        db,
        "auto_test.generate_project",
        {"version_id": version.id},
        created_by=current_user.id,
        dedupe_key=f"auto_test.generate_project:{version.id}",
    )
    log_audit(
        db,
        current_user,
        "generate",
        "auto_test_project",
        resource_id=project.id,
        resource_name=project.name,
        detail={"version_id": version.id, "operation_count": version.operation_count},
        request=request,
    )
    return {"code": 200, "message": "脚本生成任务已提交", "data": GenerationVersionOut.model_validate(version).model_dump()}


@router.get("/{project_id}/versions")
def list_versions(
    project_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    _get_project(db, project_id)
    items = (
        db.query(AutoTestGenerationVersion)
        .filter(AutoTestGenerationVersion.project_id == project_id)
        .order_by(AutoTestGenerationVersion.version_number.desc())
        .all()
    )
    return {"code": 200, "data": VersionList(total=len(items), items=items).model_dump()}


@router.get("/{project_id}/versions/{version_id}")
def get_version(
    project_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    return {"code": 200, "data": GenerationVersionOut.model_validate(_get_version(db, project_id, version_id)).model_dump()}


@router.post("/{project_id}/versions/{version_id}/regenerate")
def regenerate_version(
    request: Request,
    project_id: int,
    version_id: int,
    body: RegenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:generate")),
):
    project = _get_project(db, project_id)
    base = _get_version(db, project_id, version_id)
    if base.status not in {"completed", "generated_with_warnings"}:
        raise HTTPException(status_code=400, detail="只能基于已生成版本定向重生成")
    if not set(body.selected_operation_keys).issubset(set(base.selected_operation_keys)):
        raise HTTPException(status_code=400, detail="重生成接口必须属于基础版本")
    payload = CreateGenerationRequest(
        selected_operation_keys=base.selected_operation_keys,
        client_type=base.client_type,
        auth_config=base.auth_config,
        rule_template_id=base.rule_template_id,
        skill_ids=base.skill_ids or [],
        supplement=body.supplement if body.supplement is not None else base.supplement,
        base_version_id=base.id,
    )
    version = _create_version(
        db,
        project,
        current_user,
        payload,
        regenerate_operation_keys=body.selected_operation_keys,
    )
    enqueue_job(
        db,
        "auto_test.generate_project",
        {"version_id": version.id},
        created_by=current_user.id,
        dedupe_key=f"auto_test.generate_project:{version.id}",
    )
    log_audit(
        db,
        current_user,
        "generate",
        "auto_test_project",
        resource_id=project.id,
        resource_name=project.name,
        detail={"version_id": version.id, "base_version_id": base.id, "regenerate": body.selected_operation_keys},
        request=request,
    )
    return {"code": 200, "message": "定向重生成任务已提交", "data": GenerationVersionOut.model_validate(version).model_dump()}


@router.post("/{project_id}/versions/{version_id}/changesets")
def apply_script_changeset(
    request: Request,
    project_id: int,
    version_id: int,
    body: ScriptChangesetRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:create")),
):
    project = _get_project(db, project_id)
    base = _get_version(db, project_id, version_id)
    if base.status not in {"completed", "generated_with_warnings"} or not base.artifact_path:
        raise HTTPException(status_code=400, detail="Only a validated script version can be edited")
    try:
        files = load_version_files(base)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if project.document_type != "pytest":
        files.pop("generation_manifest.json", None)
    source_hash = (base.generation_manifest or {}).get("source_hash") or calculate_source_hash(files)
    if source_hash != body.expected_source_hash:
        raise HTTPException(status_code=409, detail="The source version changed; refresh before applying this changeset")
    try:
        for change in body.changes:
            path = safe_relative(change.path)
            if project.document_type != "pytest" and path == "generation_manifest.json":
                raise ValueError("The generated manifest is read-only")
            if change.content is None:
                files.pop(path, None)
            else:
                files[path] = change.content
        strict_requirements = project.document_type == "pytest"
        files = validate_pytest_files(files, strict_requirements=strict_requirements)
        if calculate_source_hash(files) == source_hash:
            raise ValueError("Changeset does not change the source")
        db.query(AutoTestProject).filter(AutoTestProject.id == project.id).with_for_update().one()
        latest_number = (
            db.query(AutoTestGenerationVersion.version_number)
            .filter(AutoTestGenerationVersion.project_id == project.id)
            .order_by(AutoTestGenerationVersion.version_number.desc())
            .first()
        )
        version = AutoTestGenerationVersion(
            project_id=project.id,
            version_number=(latest_number[0] if latest_number else 0) + 1,
            status="pending",
            selected_operation_keys=[],
            regenerate_operation_keys=[],
            client_type=base.client_type,
            auth_config=base.auth_config or {},
            rule_snapshot=base.rule_snapshot,
            skill_ids=base.skill_ids or [],
            skill_snapshots=base.skill_snapshots or [],
            supplement=body.description,
            base_version_id=base.id,
            operation_count=0,
            created_by=current_user.id,
        )
        db.add(version)
        db.flush()
        version = materialize_pytest_version(
            db,
            version,
            files,
            origin="edited",
            strict_requirements=strict_requirements,
        )
        log_audit(
            db,
            current_user,
            "update",
            "auto_test_project",
            resource_id=project.id,
            resource_name=project.name,
            detail={"version_id": version.id, "base_version_id": base.id},
            request=request,
        )
        return {"code": 200, "message": "Script changeset applied", "data": GenerationVersionOut.model_validate(version).model_dump()}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{project_id}/versions/{version_id}/ai-changes")
def propose_ai_changes(
    project_id: int,
    version_id: int,
    body: AIChangeRequest,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:generate")),
):
    project = _get_project(db, project_id)
    version = _get_version(db, project_id, version_id)
    if version.status not in {"completed", "generated_with_warnings"} or not version.artifact_path:
        raise HTTPException(status_code=400, detail="Only a validated script version can be changed by AI")
    try:
        proposal = propose_ai_file_changes(db, project=project, version=version, prompt=body.prompt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "message": "AI changeset is ready for review", "data": AIChangeProposalOut.model_validate(proposal).model_dump()}


@router.post("/{project_id}/versions/{version_id}/executions")
def create_script_execution(
    request: Request,
    project_id: int,
    version_id: int,
    body: ScriptExecutionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    project = _get_project(db, project_id)
    version = _get_version(db, project_id, version_id)
    if version.status not in {"completed", "generated_with_warnings"} or not version.artifact_path:
        raise HTTPException(status_code=400, detail="Only a validated script version can be executed")
    profile = profile_for_user(db, body.environment_profile_id, current_user)
    if profile.archived_at:
        raise HTTPException(status_code=400, detail="Archived environments cannot be used")
    execution = AutoTestExecution(
        project_id=project.id,
        version_id=version.id,
        environment_profile_id=profile.id,
        status="queued",
        timeout_seconds=body.timeout_seconds,
        aggregate={},
        result={},
        created_by=current_user.id,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)
    job = enqueue_job(
        db,
        "auto_test.execute_project",
        {"execution_id": execution.id},
        created_by=current_user.id,
        max_attempts=1,
        run_inline=False,
        dedupe_key=f"auto_test.execute_project:{execution.id}",
    )
    log_audit(db, current_user, "execute", "auto_test_project", resource_id=project.id, resource_name=project.name, detail={"version_id": version.id, "execution_id": execution.id}, request=request)
    return {"code": 200, "message": "API test execution queued", "data": {**ScriptExecutionOut.model_validate(execution).model_dump(), "job_id": job.id}}


@router.get("/{project_id}/executions/{execution_id}")
def get_script_execution(
    project_id: int,
    execution_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    execution = db.query(AutoTestExecution).filter(AutoTestExecution.id == execution_id, AutoTestExecution.project_id == project_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="API test execution not found")
    return {"code": 200, "data": ScriptExecutionOut.model_validate(execution).model_dump()}


@router.post("/{project_id}/executions/{execution_id}/memory")
def remember_script_execution(
    project_id: int,
    execution_id: int,
    body: AutomationMemoryInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    project = _get_project(db, project_id)
    execution = db.query(AutoTestExecution).filter(AutoTestExecution.id == execution_id, AutoTestExecution.project_id == project_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="API test execution not found")
    try:
        memory = create_verified_memory(db, execution=execution, project=project, user=current_user, problem=body.problem, strategy=body.strategy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 200, "message": "Verified experience saved", "data": AutomationMemoryOut.model_validate(memory).model_dump()}


@router.get("/{project_id}/memories")
def list_project_memories(
    project_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    _get_project(db, project_id)
    items = search_automation_memories(db, automation_type="api", resource_type="auto_test_project", resource_id=project_id, query="", limit=100)
    return {"code": 200, "data": {"items": [AutomationMemoryOut.model_validate(item).model_dump() for item in items]}}


@router.post("/{project_id}/memories/{memory_id}/publish")
def publish_project_memory(
    project_id: int,
    memory_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("automation_memory:publish")),
):
    _get_project(db, project_id)
    memory = db.query(AutomationMemory).filter(AutomationMemory.id == memory_id, AutomationMemory.resource_type == "auto_test_project", AutomationMemory.resource_id == project_id).first()
    if not memory:
        raise HTTPException(status_code=404, detail="Automation memory not found")
    memory = publish_memory(db, memory, user=current_user)
    return {"code": 200, "message": "Experience published to the team", "data": AutomationMemoryOut.model_validate(memory).model_dump()}


@router.get("/{project_id}/versions/{version_id}/files/{file_id}")
def preview_file(
    project_id: int,
    version_id: int,
    file_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    version = _get_version(db, project_id, version_id)
    manifest = version.generation_manifest or {}
    entry = next((item for item in manifest.get("files", []) if item.get("id") == file_id), None)
    if not entry or not version.artifact_path:
        raise HTTPException(status_code=404, detail="预览文件不存在")
    root = resolve_managed_file(version.artifact_path, [settings.UPLOAD_DIR])
    path = (root / entry["path"]).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="预览文件不存在")
    if path.stat().st_size > 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件过大，无法在线预览")
    data = FilePreviewOut(
        id=entry["id"],
        path=entry["path"],
        language=entry.get("language", "text"),
        size=entry.get("size", path.stat().st_size),
        content=path.read_text(encoding="utf-8"),
    )
    return {"code": 200, "data": data.model_dump()}


@router.get("/{project_id}/versions/{version_id}/download")
def download_version(
    project_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:export")),
):
    project = _get_project(db, project_id)
    version = _get_version(db, project_id, version_id)
    if version.status not in {"completed", "generated_with_warnings"} or not version.artifact_path:
        raise HTTPException(status_code=400, detail="当前版本尚不可下载")
    root = resolve_managed_file(version.artifact_path, [settings.UPLOAD_DIR])
    entries = list((version.generation_manifest or {}).get("files", []))
    handle, archive_path = tempfile.mkstemp(prefix=f"api-tests-{project_id}-v{version.version_number}-", suffix=".zip")
    os.close(handle)
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            relative = PurePosixPath(entry["path"])
            if relative.is_absolute() or ".." in relative.parts:
                os.remove(archive_path)
                raise HTTPException(status_code=500, detail="产物清单包含不安全路径")
            source = (root / relative.as_posix()).resolve()
            if root not in source.parents or not source.is_file():
                os.remove(archive_path)
                raise HTTPException(status_code=500, detail="产物清单与文件不一致")
            archive.write(source, relative.as_posix())
    safe_name = re_safe_filename(project.name)
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=f"{safe_name}-v{version.version_number}.zip",
        background=BackgroundTask(os.remove, archive_path),
    )


def re_safe_filename(value: str) -> str:
    import re

    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.") or "api-tests"
