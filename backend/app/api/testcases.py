import json
import os
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.core.files import resolve_managed_file
from app.core.logging import LOGGER as logger
from app.core.time import utc_now
from app.core.uploads import save_managed_upload
from app.db.models import User, TestCaseOutline, TestCase, TestCaseGenerationRun, TestCaseRuleTemplate
from app.services.llm_usage_service import get_outline_usage_summary, get_outlines_usage_summaries
from app.services.job_service import cancel_testcase_generation, enqueue_job
from app.services.agentic_service import get_generation_run
from app.services.testcase_service import (
    parse_outline,
    read_excel_preview,
    _generate_test_case_with_retry,
    _validate_and_clean_cases,
    _parse_expected_case_count,
    _distribute_scene_budget,
    rebuild_outline_excel,
    _load_test_case_rules,
    _load_skills_content,
)
from app.services.audit_service import log_audit
from app.services.model_runtime import routed_revision
from app.services.skill_service import validate_skill_ids
from app.services.rule_template_service import validate_rule_template_id
from app.services.testcase_execution_config import normalize_bindings, normalize_rule_config
from app.schemas.testcase import OutlineConfirmation, TestCaseOutlineOut, TestCaseOut
from app.schemas.testcase import TestCaseList

router = APIRouter(prefix="/testcases", tags=["测试用例管理"])


def _parse_and_validate_skill_ids(
    raw_skill_ids: Optional[str],
    db: Session,
    current_user: User,
    *,
    fallback: Optional[List[int]] = None,
) -> Optional[List[int]]:
    if raw_skill_ids is None:
        candidate = fallback
    else:
        try:
            candidate = json.loads(raw_skill_ids)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="skill_ids 必须是 JSON 数组") from exc
        if not isinstance(candidate, list):
            raise HTTPException(status_code=400, detail="skill_ids 必须是 JSON 数组")

    if candidate is None:
        return None
    try:
        return validate_skill_ids(db, current_user, candidate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _parse_and_validate_skill_bindings(
    raw_bindings: Optional[str],
    db: Session,
    current_user: User,
    *,
    fallback_bindings=None,
    fallback_skill_ids=None,
    scene_count: Optional[int] = None,
):
    if raw_bindings is None:
        raw = fallback_bindings
    else:
        try:
            raw = json.loads(raw_bindings)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="skill_bindings must be a JSON array") from exc
    try:
        bindings = normalize_bindings(raw, fallback_skill_ids, scene_count=scene_count)
        validate_skill_ids(db, current_user, [item["skill_id"] for item in bindings])
        return bindings
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validate_rule_id(
    template_id: Optional[int],
    db: Session,
    current_user: User,
) -> Optional[int]:
    try:
        return validate_rule_template_id(
            db,
            current_user,
            template_id,
            purpose="testcase",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _sync_outline_completion_from_coverage(db: Session, outline: TestCaseOutline) -> int:
    """Promote a repaired partial result once every outline scene has cases."""
    total_scenes = len(outline.scenes or []) or (outline.total_scenes or 0)
    generated_count = (
        db.query(func.count(TestCase.id))
        .filter(TestCase.outline_id == outline.id)
        .scalar()
    ) or 0
    covered_scenes = (
        db.query(func.count(func.distinct(TestCase.scene_index)))
        .filter(
            TestCase.outline_id == outline.id,
            TestCase.scene_index.isnot(None),
        )
        .scalar()
    ) or 0

    outline.total_scenes = total_scenes
    outline.generated_count = generated_count
    if outline.status == "partial_failed" and total_scenes > 0 and covered_scenes >= total_scenes:
        outline.status = "completed"
        outline.processed_scenes = total_scenes
        outline.error_message = None
    return covered_scenes


def _save_upload_file(upload_file, *, requirements=False) -> tuple:
    """Save uploaded file and return (filename, file_path, file_type)."""
    original_name, _, file_path, _ = save_managed_upload(
        upload_file.file,
        upload_file.filename,
        allowed_extensions={".xmind", ".md", ".xlsx", ".xls"} | ({".docx", ".pdf", ".txt"} if requirements else set()),
        max_size=settings.MAX_UPLOAD_SIZE,
        prefix="outline_",
    )
    return original_name, file_path, os.path.splitext(original_name)[1].lower()


@router.post("/outlines/create")
async def create_outline(
    request: Request,
    title: str = Form(...),
    file: UploadFile = File(None),
    supplement: str = Form(None),
    category_ids: str = Form(None),
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    experiment_id: str = Form(None),
    generation_version: str = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """创建测试用例大纲并触发异步生成 Excel（旧流程，保留用于回滚）。
    支持三种模式：
    - 仅文件：只传 file
    - 仅文字：只传 supplement（title 必填）
    - 混合：同时传 file 和 supplement
    """
    if not file and not supplement:
        raise HTTPException(status_code=400, detail="请上传文件或输入补充文字，至少提供一种输入")

    # 解析 category_ids
    parsed_category_ids = None
    if category_ids:
        try:
            parsed_category_ids = json.loads(category_ids)
            if not isinstance(parsed_category_ids, list):
                parsed_category_ids = None
        except json.JSONDecodeError:
            pass

    parsed_skill_ids = _parse_and_validate_skill_ids(skill_ids, db, current_user)

    # 确定使用的规则模板：传入优先级 > 用户默认 > None（系统默认）
    effective_template_id = rule_template_id
    if effective_template_id is None and current_user.default_rule_template_id:
        effective_template_id = current_user.default_rule_template_id
    effective_template_id = _validate_rule_id(effective_template_id, db, current_user)

    file_path = None
    file_name = None
    file_type = None
    content = ""

    if file:
        logger.info(f"[CREATE] received file: filename={file.filename}, size={file.size}, content_type={file.content_type}")
        try:
            file_name, file_path, file_type = _save_upload_file(file)
        except ValueError as e:
            logger.warning(f"[CREATE] save failed: {e}")
            raise HTTPException(status_code=400, detail=str(e))
        import os
        actual_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        logger.info(f"[CREATE] saved to {file_path}, actual_size={actual_size}")

    try:
        scenes, content = parse_outline(file_path, file_type, supplement_text=supplement)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"大纲解析失败: {str(e)}")

    outline = TestCaseOutline(
        title=title,
        file_name=file_name,
        file_path=file_path,
        content=content,
        supplement=supplement,
        status="pending",
        total_scenes=len(scenes),
        generated_count=0,
        category_ids=parsed_category_ids,
        use_rag=bool(parsed_category_ids),
        rule_template_id=effective_template_id,
        skill_ids=parsed_skill_ids,
        scenes=[s if isinstance(s, dict) else {"scene": str(s)} for s in scenes],
        experiment_id=experiment_id,
        generation_version=generation_version,
        created_by=current_user.id,
    )
    db.add(outline)
    db.commit()
    db.refresh(outline)

    # 提前提取标量值，避免闭包中访问已 detached 的 ORM 对象
    outline_id_for_task = outline.id

    enqueue_job(
        db,
        "testcase.generate",
        {
            "outline_id": outline_id_for_task,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
        },
        created_by=current_user.id,
        dedupe_key=f"testcase.generate:{outline_id_for_task}",
    )

    log_audit(
        db, current_user, "create", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={
            "input_mode": "file_only" if file and not supplement else ("text_only" if not file and supplement else "mixed"),
            "file_name": file_name,
            "category_ids": parsed_category_ids,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
            "flow": "legacy",
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "创建成功，正在生成测试用例 Excel",
        "data": TestCaseOutlineOut.model_validate(outline).model_dump(),
    }


@router.post("/outlines/create-agentic")
async def create_outline_agentic(
    request: Request,
    title: str = Form(...),
    file: UploadFile = File(None),
    supplement: str = Form(None),
    category_ids: str = Form(None),
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    skill_bindings: str = Form(None),
    experiment_id: str = Form(None),
    generation_version: str = Form(None),
    draft_first: bool = Form(False),
    model_connection_id: int = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """创建测试用例大纲，不触发旧生成流程，也不在创建阶段调用 LLM。

    场景解析推迟到 /generate-agentic 的 ParserAgent 阶段执行，
    避免 Docker 环境 LLM 不可达时创建大纲也失败。
    """
    if not file and not (supplement or "").strip():
        raise HTTPException(status_code=400, detail="请上传文件或输入补充文字，至少提供一种输入")

    parsed_category_ids = None
    if category_ids:
        try:
            parsed_category_ids = json.loads(category_ids)
            if not isinstance(parsed_category_ids, list):
                parsed_category_ids = None
        except json.JSONDecodeError:
            pass

    parsed_skill_ids = _parse_and_validate_skill_ids(skill_ids, db, current_user)
    parsed_bindings = _parse_and_validate_skill_bindings(
        skill_bindings, db, current_user, fallback_skill_ids=parsed_skill_ids
    )

    effective_template_id = rule_template_id
    if effective_template_id is None and current_user.default_rule_template_id:
        effective_template_id = current_user.default_rule_template_id
    effective_template_id = _validate_rule_id(effective_template_id, db, current_user)

    from app.services.model_connection_service import snapshot
    selected_model = snapshot(db, model_connection_id, current_user) if draft_first else None
    file_path = None
    file_name = None
    file_type = None
    content = supplement or ""

    if file:
        try:
            file_name, file_path, file_type = _save_upload_file(file, requirements=draft_first)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    parsed_scenes = []
    if not draft_first and any(binding["scope"] == "manual" for binding in parsed_bindings):
        try:
            parsed_scenes, content = parse_outline(file_path, file_type, supplement_text=supplement)
            parsed_bindings = normalize_bindings(parsed_bindings, scene_count=len(parsed_scenes))
        except (ValueError, Exception) as exc:
            raise HTTPException(status_code=400, detail=f"manual binding requires a parsed outline: {exc}") from exc

    outline = TestCaseOutline(
        title=title,
        file_name=file_name,
        file_path=file_path,
        content=content,
        supplement=supplement,
        status="outline_generating" if draft_first else "pending",
        outline_revision=1 if draft_first else None,
        total_scenes=len(parsed_scenes),
        generated_count=0,
        category_ids=parsed_category_ids,
        use_rag=bool(parsed_category_ids),
        rule_template_id=effective_template_id,
        skill_ids=parsed_skill_ids,
        skill_bindings=parsed_bindings,
        scenes=[s if isinstance(s, dict) else {"scene": str(s)} for s in parsed_scenes],
        experiment_id=experiment_id,
        generation_version=generation_version,
        created_by=current_user.id,
    )
    db.add(outline)
    if draft_first:
        db.flush()
        _queue_outline_draft(db, outline, current_user, selected_model)
    else:
        db.commit()
        db.refresh(outline)

    log_audit(
        db, current_user, "create", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={
            "input_mode": "file_only" if file and not supplement else ("text_only" if not file and supplement else "mixed"),
            "file_name": file_name,
            "category_ids": parsed_category_ids,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
            "flow": "agentic",
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "已提交大纲生成" if draft_first else "创建成功，请调用 /generate-agentic 启动 Agent 生成",
        "data": TestCaseOutlineOut.model_validate(outline).model_dump(),
    }


def _queue_outline_draft(db, outline, user, model):
    enqueue_job(db, "testcase.outline_draft", {
        "outline_id": outline.id, "revision": outline.outline_revision, "model": model,
    }, created_by=user.id, max_attempts=1, dedupe_key=f"testcase.outline_draft:{outline.id}:{outline.outline_revision}")
    db.refresh(outline)


def _get_editable_outline(db, outline_id, user):
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).with_for_update().first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    if outline.outline_revision is not None and outline.created_by != user.id and not user.is_superuser:
        raise HTTPException(status_code=403, detail="仅创建者或管理员可操作此大纲")
    return outline


@router.post("/outlines/{outline_id}/retry-draft")
def retry_outline_draft(
    outline_id: int, model_connection_id: int = Form(None), db: Session = Depends(get_db),
    user: User = Depends(check_permission("testcase:create")),
):
    from app.services.model_connection_service import snapshot

    outline = _get_editable_outline(db, outline_id, user)
    if outline.status != "outline_failed" or outline.outline_revision is None:
        raise HTTPException(status_code=409, detail="当前大纲不能重试")
    selected_model = snapshot(db, model_connection_id, user)
    outline.outline_revision += 1
    outline.status = "outline_generating"
    outline.error_message = None
    _queue_outline_draft(db, outline, user, selected_model)
    return {"code": 200, "data": TestCaseOutlineOut.model_validate(outline).model_dump()}


@router.put("/outlines/{outline_id}/confirm")
def confirm_outline_draft(
    outline_id: int, payload: OutlineConfirmation, request: Request, db: Session = Depends(get_db),
    user: User = Depends(check_permission("testcase:create")),
):
    outline = _get_editable_outline(db, outline_id, user)
    if outline.status != "outline_draft" or outline.outline_revision != payload.revision:
        raise HTTPException(status_code=409, detail="大纲已更新，请刷新后再确认")
    choices = [(item.module, item.scene) for item in payload.scenes]
    if len(set(choices)) != len(choices):
        raise HTTPException(status_code=400, detail="同一模块下的测试点不能重复")
    try:
        outline.skill_bindings = normalize_bindings(outline.skill_bindings, scene_count=len(payload.scenes))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    outline.scenes = [item.model_dump() for item in payload.scenes]
    outline.total_scenes = len(payload.scenes)
    outline.outline_revision += 1
    outline.outline_confirmed_at = utc_now()
    outline.status = "pending"
    db.commit()
    log_audit(db, user, "update", "testcase", resource_id=outline_id, request=request,
              detail={"operation": "confirm_outline", "scene_count": len(payload.scenes)})
    return {"code": 200, "data": TestCaseOutlineOut.model_validate(outline).model_dump()}


@router.post("/outlines/{outline_id}/generate-agentic")
def generate_agentic(
    request: Request,
    outline_id: int,
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    skill_bindings: str = Form(None),
    count_override: str = Form(None),
    model_connection_id: int = Form(None),
    max_review_rounds: int = Form(2, ge=0, le=4),
    enable_planner: bool = Form(True),
    enable_reviewer: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """触发 Agentic 测试用例生成流程。"""
    outline = _get_editable_outline(db, outline_id, current_user)
    if outline.outline_revision is not None and outline.outline_confirmed_at is None:
        raise HTTPException(status_code=409, detail="请先确认测试大纲")
    if outline.status == "generating":
        raise HTTPException(status_code=409, detail="此大纲已有运行中的用例生成任务")

    parsed_skill_ids = _parse_and_validate_skill_ids(
        skill_ids,
        db,
        current_user,
        fallback=outline.skill_ids,
    )
    parsed_bindings = _parse_and_validate_skill_bindings(
        skill_bindings,
        db,
        current_user,
        fallback_bindings=outline.skill_bindings,
        fallback_skill_ids=parsed_skill_ids,
        scene_count=len(outline.scenes or []) or None,
    )
    parsed_count_override = None
    if count_override:
        try:
            parsed_count_override = json.loads(count_override)
            if not isinstance(parsed_count_override, dict):
                raise ValueError("请提供对象")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"count_override invalid: {exc}") from exc

    effective_template_id = rule_template_id or outline.rule_template_id
    effective_template_id = _validate_rule_id(effective_template_id, db, current_user)
    template = db.get(TestCaseRuleTemplate, effective_template_id) if effective_template_id else None
    try:
        policy = {**normalize_rule_config(template.execution_config if template else None)["count_policy"], **(parsed_count_override or {})}
        policy = normalize_rule_config({"count_policy": policy})["count_policy"]
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"无效的用例数量规则：{exc}") from exc
    if outline.outline_confirmed_at and policy["mode"] == "fixed_total" and policy["total"] < len(outline.scenes or []):
        raise HTTPException(status_code=400, detail=f"固定总数至少为 {len(outline.scenes)}，才能给每个确认的测试点分配用例")

    from app.services.model_connection_service import snapshot
    selected_model = snapshot(db, model_connection_id, current_user)

    # 标记为生成中
    from sqlalchemy import update
    db.execute(
        update(TestCaseOutline)
        .where(TestCaseOutline.id == outline_id)
        .values(
            status="generating",
            total_scenes=len(outline.scenes or []) if outline.outline_confirmed_at else 0,
            processed_scenes=0,
            generated_count=0,
            result_file_path=None,
            error_message=None,
        )
    )
    # 提前创建 run 记录，让前端可以立即拿到 run_id 轮询
    run = TestCaseGenerationRun(outline_id=outline_id, status="pending", created_by=current_user.id, effective_config={"model": selected_model})
    db.add(run)
    db.flush()
    run_id_for_task = run.id

    outline_id_for_task = outline.id
    outline_category_ids = outline.category_ids
    outline_experiment_id = outline.experiment_id
    outline_generation_version = outline.generation_version

    enqueue_job(
        db,
        "testcase.agentic",
        {
            "outline_id": outline_id_for_task,
            "run_id": run_id_for_task,
            "category_ids": outline_category_ids,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
            "skill_bindings": parsed_bindings,
            "count_override": parsed_count_override,
            "experiment_id": outline_experiment_id,
            "generation_version": outline_generation_version,
            "max_review_rounds": max_review_rounds,
            "enable_planner": enable_planner,
            "enable_reviewer": enable_reviewer,
        },
        created_by=current_user.id,
    )

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={
            "operation": "generate_agentic",
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
            "skill_bindings": parsed_bindings,
            "count_override": parsed_count_override,
            "run_id": run_id_for_task,
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "已提交 Agent 生成任务",
        "data": {"outline_id": outline_id, "run_id": run_id_for_task, "status": "pending"},
    }


@router.get("/generation-runs/{run_id}")
def get_generation_run_detail(
    run_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """查询 Agentic 生成运行状态与日志。"""
    run = get_generation_run(db, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="运行记录不存在")

    return {
        "code": 200,
        "data": {
            "run_id": run.id,
            "outline_id": run.outline_id,
            "status": run.status,
            "current_agent": run.current_agent,
            "progress": {
                "total_scenes": run.total_scenes,
                "processed_scenes": run.processed_scenes,
                "review_round": run.review_round,
            },
            "generated_count": run.generated_count,
            "plan_summary": run.plan_summary,
            "review_summary": run.review_summary,
            "effective_config": run.effective_config,
            "scene_skill_snapshots": run.scene_skill_snapshots,
            "count_diagnostics": run.count_diagnostics,
            "logs": run.agent_logs or [],
            "error_message": run.error_message,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "updated_at": run.updated_at.isoformat() if run.updated_at else None,
        },
    }


@router.post("/generation-runs/{run_id}/cancel")
def cancel_generation_run(
    request: Request,
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create")),
):
    run = get_generation_run(db, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Generation run not found")
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == run.outline_id).first()
    if outline and not (current_user.is_superuser or outline.created_by == current_user.id):
        raise HTTPException(status_code=403, detail="Only the creator may cancel this generation run")
    if not cancel_testcase_generation(db, run_id):
        raise HTTPException(status_code=409, detail="Generation run is not active")
    log_audit(
        db, current_user, "update", "testcase",
        resource_id=run.outline_id,
        resource_name=outline.title if outline else str(run.outline_id),
        detail={"operation": "cancel_generation", "run_id": run_id},
        request=request,
    )
    return {"code": 200, "message": "Generation cancellation requested"}


@router.get("/outlines")
def get_outlines(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取测试大纲列表。"""
    from sqlalchemy import func
    total = db.query(TestCaseOutline).count()
    items = (
        db.query(TestCaseOutline)
        .order_by(TestCaseOutline.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    # 批量统计每个大纲“实际有用例的测试点数”（去重 scene_index），用于真实覆盖率
    outline_ids = [o.id for o in items]
    coverage_map: dict = {}
    if outline_ids:
        coverage_rows = (
            db.query(
                TestCase.outline_id,
                func.count(func.distinct(TestCase.scene_index)),
            )
            .filter(TestCase.outline_id.in_(outline_ids))
            .filter(TestCase.scene_index.isnot(None))
            .group_by(TestCase.outline_id)
            .all()
        )
        coverage_map = {oid: cnt for oid, cnt in coverage_rows}

    # 批量查询每个大纲最新的 Agent 生成 run_id
    latest_run_map: dict = {}
    if outline_ids:
        latest_run_rows = (
            db.query(
                TestCaseGenerationRun.outline_id,
                func.max(TestCaseGenerationRun.id).label("latest_run_id"),
            )
            .filter(TestCaseGenerationRun.outline_id.in_(outline_ids))
            .group_by(TestCaseGenerationRun.outline_id)
            .all()
        )
        latest_run_map = {oid: rid for oid, rid in latest_run_rows}

    usage_map = get_outlines_usage_summaries(db, outline_ids)

    def _dump(o):
        d = TestCaseOutlineOut.model_validate(o).model_dump()
        d["covered_scenes"] = coverage_map.get(o.id, 0)
        d["latest_run_id"] = latest_run_map.get(o.id)
        usage = usage_map.get(o.id, {"total_tokens": 0, "cost_usd": 0})
        d["llm_tokens"] = usage["total_tokens"]
        d["llm_cost_usd"] = usage["cost_usd"]
        return d

    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [_dump(o) for o in items],
        },
    }


@router.get("/outlines/{outline_id}")
def get_outline_detail(
    outline_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取大纲详情。"""
    from sqlalchemy import func
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    covered = (
        db.query(func.count(func.distinct(TestCase.scene_index)))
        .filter(TestCase.outline_id == outline_id)
        .filter(TestCase.scene_index.isnot(None))
        .scalar()
    ) or 0
    latest_run_id = (
        db.query(TestCaseGenerationRun.id)
        .filter(TestCaseGenerationRun.outline_id == outline_id)
        .order_by(TestCaseGenerationRun.created_at.desc())
        .first()
    )
    data = TestCaseOutlineOut.model_validate(outline).model_dump()
    data["covered_scenes"] = covered
    data["latest_run_id"] = latest_run_id[0] if latest_run_id else None
    usage = get_outline_usage_summary(db, outline_id)
    data["llm_tokens"] = usage["total_tokens"]
    data["llm_cost_usd"] = usage["cost_usd"]
    return {"code": 200, "data": data}


@router.delete("/outlines/{outline_id}")
def delete_outline(
    request: Request,
    outline_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:delete"))
):
    """删除大纲及关联文件。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    title = outline.title
    # 删除原始大纲文件
    if outline.file_path and os.path.exists(outline.file_path):
        try:
            os.remove(outline.file_path)
        except Exception:
            pass

    # 删除生成的 Excel 文件
    if outline.result_file_path and os.path.exists(outline.result_file_path):
        try:
            os.remove(outline.result_file_path)
        except Exception:
            pass

    db.delete(outline)
    db.commit()

    log_audit(
        db, current_user, "delete", "testcase",
        resource_id=outline_id,
        resource_name=title,
        request=request,
    )

    return {"code": 200, "message": "删除成功"}


@router.post("/outlines/{outline_id}/regenerate")
def regenerate_outline(
    request: Request,
    outline_id: int,
    rule_template_id: int = Form(None),
    skill_ids: str = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """重新生成测试用例 Excel。可临时切换规则模板。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    if outline.outline_revision is not None:
        raise HTTPException(status_code=409, detail="已启用大纲确认，请使用 Agent 用例生成入口")
    effective_template_id = rule_template_id or outline.rule_template_id
    effective_template_id = _validate_rule_id(effective_template_id, db, current_user)

    # 文件模式下检查原始文件是否存在；纯文字模式无需检查
    if outline.file_path and not os.path.exists(outline.file_path):
        raise HTTPException(status_code=400, detail="原始文件不存在，无法重新生成")

    # 删除旧的生成结果
    if outline.result_file_path and os.path.exists(outline.result_file_path):
        try:
            os.remove(outline.result_file_path)
        except Exception:
            pass

    # 如果传了新的模板 ID，更新 outline 记录
    if rule_template_id is not None:
        outline.rule_template_id = effective_template_id

    # 解析并更新 skill_ids
    parsed_skill_ids = _parse_and_validate_skill_ids(
        skill_ids,
        db,
        current_user,
        fallback=outline.skill_ids,
    )
    if skill_ids is not None:
        outline.skill_ids = parsed_skill_ids

    ext = os.path.splitext(outline.file_name)[1].lower() if outline.file_name else None

    # 仅文字模式下，如果 supplement 为空，尝试回退到 content
    supplement_text = outline.supplement or outline.content
    logger.info(
        f"[REGENERATE] outline_id={outline_id}, file_path={outline.file_path}, "
        f"has_supplement={bool(outline.supplement)}, has_content={bool(outline.content)}, "
        f"uses_text={bool(supplement_text)}, template_id={effective_template_id}"
    )

    try:
        scenes, _ = parse_outline(outline.file_path, ext, supplement_text=supplement_text)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"大纲解析失败: {str(e)}")

    outline.total_scenes = len(scenes)
    outline.scenes = [s if isinstance(s, dict) else {"scene": str(s)} for s in scenes]
    outline.generated_count = 0
    outline.status = "generating"
    outline.error_message = None
    outline.result_file_path = None
    db.commit()

    # 提前提取标量值，避免闭包中访问已 detached 的 ORM 对象
    outline_id_for_task = outline.id
    outline_category_ids = outline.category_ids

    enqueue_job(
        db,
        "testcase.generate",
        {
            "outline_id": outline_id_for_task,
            "rule_template_id": effective_template_id,
            "skill_ids": parsed_skill_ids,
        },
        created_by=current_user.id,
        dedupe_key=f"testcase.generate:{outline_id_for_task}",
    )

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={"operation": "regenerate", "rule_template_id": effective_template_id, "skill_ids": parsed_skill_ids},
        request=request,
    )

    return {"code": 200, "message": "正在重新生成测试用例 Excel"}


@router.get("/outlines/{outline_id}/preview")
def preview_outline(
    outline_id: int,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """预览生成的 Excel 内容（支持分页）。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    # 按数据库最新用例重建 Excel（排除已驳回），确保预览反映重新生成/审批后的最新状态
    rebuilt = rebuild_outline_excel(db, outline_id)
    if not rebuilt or not os.path.exists(rebuilt):
        raise HTTPException(status_code=400, detail="生成结果不存在，请等待生成完成或重新生成")

    try:
        rows, total = read_excel_preview(rebuilt, limit=limit, offset=offset)
        return {"code": 200, "data": {"rows": rows, "total": total}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"预览失败: {str(e)}")


@router.get("/outlines/{outline_id}/download")
def download_outline(
    outline_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:export"))
):
    """下载生成的 Excel 文件。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    # 按数据库最新用例重建 Excel（排除已驳回），确保下载反映最新状态
    rebuilt = rebuild_outline_excel(db, outline_id)
    if not rebuilt or not os.path.exists(rebuilt):
        raise HTTPException(status_code=400, detail="生成结果不存在，请等待生成完成或重新生成")

    # 记录下载次数
    outline.download_count = (outline.download_count or 0) + 1
    db.commit()

    try:
        safe_path = resolve_managed_file(rebuilt, [settings.UPLOAD_DIR])
    except ValueError:
        raise HTTPException(status_code=404, detail="Generated file is unavailable")
    return FileResponse(
        safe_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{outline.title}_测试用例.xlsx",
    )


@router.get("/outlines/{outline_id}/scenes")
def get_outline_scenes(
    outline_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view"))
):
    """获取大纲的测试点（scenes）列表。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")
    scenes = outline.scenes or []
    stats_by_scene = {
        scene_index: {
            "case_count": case_count,
            "approved_count": approved_count or 0,
            "rejected_count": rejected_count or 0,
        }
        for scene_index, case_count, approved_count, rejected_count in (
            db.query(
                TestCase.scene_index,
                func.count(TestCase.id),
                func.sum(case((TestCase.approval_status == "approved", 1), else_=0)),
                func.sum(case((TestCase.approval_status == "rejected", 1), else_=0)),
            )
            .filter(TestCase.outline_id == outline_id, TestCase.scene_index.isnot(None))
            .group_by(TestCase.scene_index)
            .all()
        )
    }
    return {
        "code": 200,
        "data": [
            {
                "index": i,
                "scene": s.get("scene", "") if isinstance(s, dict) else str(s),
                "requirement": s.get("requirement", "") if isinstance(s, dict) else "",
                "iteration_version": s.get("iteration_version", "") if isinstance(s, dict) else "",
                **stats_by_scene.get(
                    i,
                    {"case_count": 0, "approved_count": 0, "rejected_count": 0},
                ),
            }
            for i, s in enumerate(scenes)
        ],
    }


@router.get("/outlines/{outline_id}/test-cases")
def get_outline_test_cases(
    outline_id: int,
    scene_index: Optional[int] = Query(None),
    match_status: Optional[str] = Query(None),
    approval_status: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取大纲生成的测试用例列表，支持按场景、匹配状态、审批状态筛选。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    query = db.query(TestCase).filter(TestCase.outline_id == outline_id)
    if scene_index is not None:
        query = query.filter(TestCase.scene_index == scene_index)
    if match_status:
        query = query.filter(TestCase.match_status == match_status)
    if approval_status:
        query = query.filter(TestCase.approval_status == approval_status)

    total = query.count()
    items = query.order_by(TestCase.scene_index.asc().nullslast(), TestCase.id.asc()).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": TestCaseList(total=total, items=items).model_dump(),
    }


@router.post("/test-cases/{case_id}/match")
def match_test_case(
    request: Request,
    case_id: int,
    scene_index: int = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """将测试用例匹配到指定大纲测试点；scene_index=-1 表示取消匹配。"""
    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")

    if scene_index == -1:
        case.scene_index = None
        case.match_status = "unmatched"
        case.matched_by = "manual"
    else:
        outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == case.outline_id).first()
        scenes = outline.scenes or [] if outline else []
        max_index = len(scenes) - 1
        if max_index >= 0 and not (0 <= scene_index <= max_index):
            raise HTTPException(status_code=400, detail=f"scene_index 必须在 0~{max_index} 之间")

        case.scene_index = scene_index
        case.match_status = "matched"
        case.matched_by = "manual"
        db.flush()
        if outline:
            _sync_outline_completion_from_coverage(db, outline)
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=case.id,
        resource_name=case.title,
        detail={"operation": "match", "scene_index": scene_index, "outline_id": case.outline_id},
        request=request,
    )
    return {"code": 200, "message": "匹配成功", "data": TestCaseOut.model_validate(case).model_dump()}


@router.post("/test-cases/{case_id}/approve")
def approve_test_case(
    request: Request,
    case_id: int,
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """审批单条测试用例。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")

    case.approval_status = approval_status
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=case.id,
        resource_name=case.title,
        detail={"operation": "approve", "approval_status": approval_status, "outline_id": case.outline_id},
        request=request,
    )
    return {"code": 200, "message": "审批成功", "data": TestCaseOut.model_validate(case).model_dump()}


@router.post("/outlines/{outline_id}/batch-approve")
def batch_approve_test_cases(
    request: Request,
    outline_id: int,
    case_ids: str = Form(...),
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """批量审批测试用例。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    try:
        ids = json.loads(case_ids)
        if not isinstance(ids, list):
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="case_ids 必须是 JSON 数组")

    updated = (
        db.query(TestCase)
        .filter(TestCase.outline_id == outline_id)
        .filter(TestCase.id.in_(ids))
        .update({"approval_status": approval_status}, synchronize_session=False)
    )
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline_id,
        resource_name="批量审批",
        detail={"operation": "batch_approve", "count": updated, "approval_status": approval_status},
        request=request,
    )
    return {"code": 200, "message": "批量审批成功", "data": {"updated_count": updated}}


@router.post("/outlines/{outline_id}/finish-review")
def finish_outline_review(
    request: Request,
    outline_id: int,
    approval_status: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """完成大纲审批。"""
    if approval_status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="approval_status 只能是 approved 或 rejected")

    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise HTTPException(status_code=404, detail="大纲不存在")

    if approval_status == "approved":
        covered_scenes = _sync_outline_completion_from_coverage(db, outline)
        total_scenes = len(outline.scenes or []) or (outline.total_scenes or 0)
        uncovered_scenes = max(0, total_scenes - covered_scenes)
        if uncovered_scenes:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"仍有 {uncovered_scenes} 个测试点未覆盖，"
                    "请补齐用例后再通过审批"
                ),
            )

    outline.approval_status = approval_status
    outline.reviewed_by = current_user.id
    outline.reviewed_at = utc_now()
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline.id,
        resource_name=outline.title,
        detail={"operation": "finish_review", "approval_status": approval_status},
        request=request,
    )
    return {"code": 200, "message": "审批完成"}


@router.post("/test-cases/{case_id}/regenerate")
@routed_revision
def regenerate_test_case(
    request: Request,
    case_id: int,
    instruction: str = Form(""),
    model_connection_id: int = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """按用户指令重新生成单条测试用例（就地更新，保留 id/scene_index）。"""
    case = db.query(TestCase).filter(TestCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")

    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == case.outline_id).first()
    scenes = (outline.scenes or []) if outline else []

    # 取场景信息：优先用 scene_index 对应的大纲场景，否则用用例自身字段兜底
    scene_text = case.title
    requirement = case.requirement
    iteration_version = None
    scene_idx = case.scene_index if case.scene_index is not None else 0
    if 0 <= scene_idx < len(scenes):
        s = scenes[scene_idx]
        if isinstance(s, dict):
            scene_text = s.get("scene") or scene_text
            requirement = s.get("requirement") or requirement
            iteration_version = s.get("iteration_version")

    supplement = (outline.supplement or outline.content) if outline else None

    if outline:
        try:
            validate_skill_ids(db, current_user, outline.skill_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _validate_rule_id(outline.rule_template_id, db, current_user)

    try:
        results = _generate_test_case_with_retry(
            scene_text,
            requirement=requirement,
            iteration_version=iteration_version,
            supplement=supplement,
            rules_content=_load_test_case_rules(template_id=outline.rule_template_id, db=db) if outline else "",
            skills_content=_load_skills_content(skill_ids=outline.skill_ids, db=db) if outline else "",
            scene_index=scene_idx,
            scene_count=len(scenes) or 1,
            outline_id=case.outline_id,
            max_cases_per_scene=1,
            extra_instruction=instruction,
            max_retries=2,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新生成失败: {str(e)}")

    results = _validate_and_clean_cases(results)
    if not results:
        raise HTTPException(status_code=422, detail="重新生成结果未通过质量校验，请调整指令后重试")

    new = results[0]
    case.title = new.get("title") or case.title
    case.module = new.get("module") or case.module
    case.requirement = new.get("requirement") or case.requirement
    case.priority = new.get("priority", "中")
    case.precondition = new.get("precondition")
    case.owner = new.get("owner")
    case.steps = new.get("steps", [])
    case.expected_result = new.get("expected_result")
    case.test_data = new.get("test_data")
    case.approval_status = "pending"
    db.commit()
    db.refresh(case)

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=case.id,
        resource_name=case.title,
        detail={"operation": "regenerate_case", "instruction": instruction[:200]},
        request=request,
    )
    return {"code": 200, "message": "重新生成成功", "data": TestCaseOut.model_validate(case).model_dump()}


@router.post("/outlines/{outline_id}/scenes/{scene_index}/regenerate")
@routed_revision
def regenerate_scene_cases(
    request: Request,
    outline_id: int,
    scene_index: int,
    instruction: str = Form(""),
    model_connection_id: int = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """按用户指令对某个测试点（场景）重新生成用例，替换该测试点下的全部用例。"""
    outline = _get_editable_outline(db, outline_id, current_user)
    if outline.status == "generating":
        raise HTTPException(status_code=409, detail="请等待当前用例生成完成后再重生成测试点")

    if outline.outline_revision is not None and outline.outline_confirmed_at is None:
        raise HTTPException(status_code=409, detail="请先确认测试大纲")
    scenes = outline.scenes or []
    if not (0 <= scene_index < len(scenes)):
        raise HTTPException(status_code=400, detail=f"scene_index 越界（应在 0~{max(0, len(scenes) - 1)} 之间）")

    s = scenes[scene_index]
    scene_text = s.get("scene", "") if isinstance(s, dict) else str(s)
    requirement = s.get("requirement") if isinstance(s, dict) else None
    iteration_version = s.get("iteration_version") if isinstance(s, dict) else None
    supplement = outline.supplement or outline.content

    try:
        validate_skill_ids(db, current_user, outline.skill_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _validate_rule_id(outline.rule_template_id, db, current_user)

    # 加载规则模板和技能内容
    rules_content = _load_test_case_rules(template_id=outline.rule_template_id, db=db)
    skills_content = _load_skills_content(skill_ids=outline.skill_ids, db=db)

    # 数量预算（沿用批量生成口径：余数均摊，取该场景的配额）
    if outline.outline_confirmed_at:
        latest_run = db.query(TestCaseGenerationRun).filter_by(outline_id=outline_id).order_by(TestCaseGenerationRun.id.desc()).first()
        plan = (latest_run.plan_summary or {}).get(str(scene_index), {}) if latest_run else {}
        max_per_scene = plan.get("max_count")
    else:
        expected_total = _parse_expected_case_count(supplement)
        budgets = _distribute_scene_budget(expected_total, len(scenes))
        max_per_scene = budgets[scene_index] if scene_index < len(budgets) else None

    try:
        results = _generate_test_case_with_retry(
            scene_text,
            requirement=requirement,
            iteration_version=iteration_version,
            supplement=supplement,
            rules_content=rules_content,
            skills_content=skills_content,
            scene_index=scene_index,
            scene_count=len(scenes),
            max_cases_per_scene=max_per_scene,
            extra_instruction=instruction,
            outline_id=outline_id,
            max_retries=2,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新生成失败: {str(e)}")

    results = _validate_and_clean_cases(results)
    if max_per_scene is not None:
        results = results[:max(0, int(max_per_scene))]
    if not results:
        raise HTTPException(status_code=422, detail="重新生成结果未通过质量校验，请调整指令后重试")

    # 删除该测试点旧用例后插入新用例
    db.query(TestCase).filter(
        TestCase.outline_id == outline_id,
        TestCase.scene_index == scene_index,
    ).delete(synchronize_session=False)

    created = 0
    for new in results:
        tc = TestCase(
            outline_id=outline_id,
            requirement=new.get("requirement"),
            module=new.get("module"),
            title=new.get("title"),
            case_type=new.get("case_type", "测试用例"),
            priority=new.get("priority", "中"),
            precondition=new.get("precondition"),
            owner=new.get("owner"),
            steps=new.get("steps", []),
            expected_result=new.get("expected_result"),
            test_data=new.get("test_data"),
            status="草稿",
            scene_index=scene_index,
            match_status="matched",
            matched_by="ai",
            approval_status="pending",
            experiment_id=outline.experiment_id,
            generation_version=outline.generation_version,
        )
        db.add(tc)
        created += 1
    db.flush()
    _sync_outline_completion_from_coverage(db, outline)
    db.commit()

    log_audit(
        db, current_user, "update", "testcase",
        resource_id=outline_id,
        resource_name=outline.title,
        detail={"operation": "regenerate_scene", "scene_index": scene_index, "count": created, "instruction": instruction[:200]},
        request=request,
    )
    return {"code": 200, "message": f"已重新生成 {created} 条用例", "data": {"count": created}}
