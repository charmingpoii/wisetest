from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Collection

from sqlalchemy import and_, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import LOGGER as logger
from app.core.config import settings
from app.core.time import utc_now
from app.db.models import (
    AutoTestGenerationVersion,
    AutoTestExecution,
    BackgroundJob,
    Document,
    TestCaseGenerationRun,
    TestCaseOutline,
    UITestExecutionTask,
    UITestScenario,
    UITestScriptBuild,
    UITestScriptVersion,
    User,
    WikiNote,
    WorkerHeartbeat,
)


def enqueue_job(
    db: Session,
    task_type: str,
    payload: dict[str, Any],
    *,
    created_by: int | None = None,
    max_attempts: int = 3,
    run_inline: bool | None = None,
    dedupe_key: str | None = None,
) -> BackgroundJob:
    if dedupe_key:
        existing = (
            db.query(BackgroundJob)
            .filter(BackgroundJob.dedupe_key == dedupe_key)
            .filter(BackgroundJob.status.in_(["pending", "running"]))
            .first()
        )
        if existing:
            return existing
    job = BackgroundJob(
        task_type=task_type,
        dedupe_key=dedupe_key,
        payload=payload,
        created_by=created_by,
        max_attempts=max_attempts,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not dedupe_key:
            raise
        existing = (
            db.query(BackgroundJob)
            .filter(BackgroundJob.dedupe_key == dedupe_key)
            .filter(BackgroundJob.status.in_(["pending", "running"]))
            .first()
        )
        if not existing:
            raise
        return existing
    db.refresh(job)
    should_run_inline = settings.BACKGROUND_JOBS_INLINE if run_inline is None else run_inline
    if should_run_inline:
        # FastAPI async endpoints already own an event loop; run sync handlers in a thread.
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(_execute_inline_job, db, job).result()
        db.refresh(job)
    return job


def reconcile_pending_document_jobs(db: Session) -> int:
    """Attach real jobs to pending document states after schema upgrades or restarts."""
    active = db.query(BackgroundJob).filter(
        BackgroundJob.status.in_(["pending", "running"]),
        BackgroundJob.task_type.in_(["document.index", "document.preview.convert"]),
    ).all()
    active_keys = {
        (job.task_type, int((job.payload or {}).get("document_id")))
        for job in active
        if (job.payload or {}).get("document_id") is not None
    }
    queued = 0
    pending_documents = db.query(Document).filter(
        or_(Document.parse_status == "pending", Document.index_status == "pending")
    ).all()
    for document in pending_documents:
        key = ("document.index", document.id)
        if key in active_keys:
            continue
        enqueue_job(
            db,
            "document.index",
            {"document_id": document.id},
            created_by=document.uploaded_by,
            dedupe_key=f"document.index:{document.id}",
            run_inline=False,
        )
        queued += 1
    pending_previews = db.query(Document).filter(Document.preview_status == "pending").all()
    for document in pending_previews:
        key = ("document.preview.convert", document.id)
        if key in active_keys:
            continue
        enqueue_job(
            db,
            "document.preview.convert",
            {"document_id": document.id},
            created_by=document.uploaded_by,
            dedupe_key=f"document.preview.convert:{document.id}",
            run_inline=False,
        )
        queued += 1
    return queued


def _execute_inline_job(db: Session, job: BackgroundJob) -> None:
    try:
        job.status = "running"
        job.attempts += 1
        db.commit()
        execute_job(db, job)
        complete_job(db, job.id)
    except Exception as exc:
        db.rollback()
        fail_job(db, job, exc)
        raise


def claim_next_job(
    db: Session,
    lease_seconds: int = 600,
    allowed_task_types: Collection[str] | None = None,
) -> BackgroundJob | None:
    now = utc_now()
    query = (
        db.query(BackgroundJob)
        .filter(BackgroundJob.available_at <= now)
        .filter(
            or_(
                and_(BackgroundJob.status == "pending", BackgroundJob.attempts < BackgroundJob.max_attempts),
                and_(BackgroundJob.status == "running", BackgroundJob.lease_until < now),
            )
        )
    )
    if allowed_task_types is not None:
        if not allowed_task_types:
            db.rollback()
            return None
        query = query.filter(BackgroundJob.task_type.in_(allowed_task_types))
    job = (
        query
        .order_by(BackgroundJob.created_at.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if not job:
        db.rollback()
        return None
    if job.status == "running" and job.attempts >= job.max_attempts:
        job.status = "failed"
        job.lease_until = None
        job.last_error = job.last_error or "Worker lease expired after the final attempt"
        _mark_domain_failed(db, job, job.last_error)
        db.commit()
        return claim_next_job(db, lease_seconds, allowed_task_types)
    job.status = "running"
    job.attempts += 1
    job.lease_until = now + timedelta(seconds=lease_seconds)
    job.last_error = None
    db.commit()
    db.refresh(job)
    return job


def complete_job(db: Session, job_id: int) -> None:
    db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status == "running")
        .values(status="completed", lease_until=None, updated_at=utc_now())
    )
    db.commit()


def is_job_cancelled(db: Session, job_id: int) -> bool:
    status = db.query(BackgroundJob.status).filter(BackgroundJob.id == job_id).scalar()
    return status == "cancelled"


def cancel_testcase_generation(db: Session, run_id: int) -> bool:
    """Cooperatively cancel an agentic testcase generation run."""
    run = db.query(TestCaseGenerationRun).filter(TestCaseGenerationRun.id == run_id).first()
    if not run or run.status not in {"pending", "parsing", "planning", "retrieving", "generating", "reviewing", "formatting"}:
        return False

    jobs = (
        db.query(BackgroundJob)
        .filter(BackgroundJob.task_type == "testcase.agentic")
        .filter(BackgroundJob.status.in_(["pending", "running"]))
        .all()
    )
    for job in jobs:
        if (job.payload or {}).get("run_id") == run_id:
            job.status = "cancelled"
            job.lease_until = None
            job.last_error = "Cancelled by user"
            job.updated_at = utc_now()

    run.status = "cancelled"
    run.current_agent = None
    run.error_message = "Cancelled by user"
    run.updated_at = utc_now()
    db.execute(
        update(TestCaseOutline)
        .where(TestCaseOutline.id == run.outline_id)
        .values(status="cancelled", error_message="Cancelled by user")
    )
    db.commit()
    return True


def renew_job_lease(db: Session, job_id: int, lease_seconds: int = 600) -> bool:
    result = db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status == "running")
        .values(
            lease_until=utc_now() + timedelta(seconds=lease_seconds),
            updated_at=utc_now(),
        )
    )
    db.commit()
    return bool(result.rowcount)


def fail_job(db: Session, job: BackgroundJob, error: Exception) -> None:
    retry = job.attempts < job.max_attempts
    result = db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job.id, BackgroundJob.status == "running")
        .values(
            status="pending" if retry else "failed",
            available_at=utc_now() + timedelta(seconds=min(300, 2 ** job.attempts * 5)),
            lease_until=None,
            last_error=str(error)[:2000],
            updated_at=utc_now(),
        )
    )
    if not result.rowcount:
        db.commit()
        return
    if not retry:
        _mark_domain_failed(db, job, str(error))
    elif job.task_type == "auto_test.generate_project" and (job.payload or {}).get("version_id"):
        db.execute(
            update(AutoTestGenerationVersion)
            .where(AutoTestGenerationVersion.id == job.payload["version_id"])
            .values(status="pending", error_message=None)
        )
    db.commit()


def _mark_domain_failed(db: Session, job: BackgroundJob, message: str) -> None:
    payload = job.payload or {}
    if job.task_type == "document.index" and payload.get("document_id"):
        document = db.query(Document).filter(Document.id == payload["document_id"]).first()
        if document:
            document.status = "failed"
            document.error_message = message[:1000]
            if document.parse_status == "completed":
                document.index_status = "failed"
                document.index_error = message[:1000]
            else:
                document.parse_status = "failed"
                document.parse_error = message[:1000]
    if job.task_type == "document.wiki" and payload.get("document_id"):
        db.execute(
            update(Document)
            .where(Document.id == payload["document_id"])
            .values(wiki_status="failed", wiki_error_message=message[:1000])
        )
    if job.task_type == "document.preview.convert" and payload.get("document_id"):
        db.execute(
            update(Document)
            .where(Document.id == payload["document_id"])
            .values(preview_status="failed", preview_error=message[:1000])
        )
    if job.task_type == "wiki_note.index" and payload.get("note_id"):
        db.execute(
            update(WikiNote)
            .where(WikiNote.id == payload["note_id"])
            .values(index_status="failed", index_error=message[:1000])
        )
    if job.task_type == "testcase.outline_draft" and payload.get("outline_id"):
        db.execute(update(TestCaseOutline).where(
            TestCaseOutline.id == payload["outline_id"],
            TestCaseOutline.outline_revision == payload["revision"],
            TestCaseOutline.status == "outline_generating",
        ).values(status="outline_failed", error_message="大纲生成失败，请检查需求或模型连接后重试。"))
    elif job.task_type.startswith("testcase.") and payload.get("outline_id"):
        db.execute(
            update(TestCaseOutline)
            .where(TestCaseOutline.id == payload["outline_id"])
            .values(status="failed", error_message=message[:1000])
        )
    if payload.get("run_id"):
        db.execute(
            update(TestCaseGenerationRun)
            .where(TestCaseGenerationRun.id == payload["run_id"])
            .values(status="failed", error_message=message[:1000])
        )
    if job.task_type == "auto_test.generate_project" and payload.get("version_id"):
        db.execute(
            update(AutoTestGenerationVersion)
            .where(AutoTestGenerationVersion.id == payload["version_id"])
            .values(status="failed", error_message=message[:1000])
        )
    if job.task_type == "auto_test.execute_project" and payload.get("execution_id"):
        db.execute(
            update(AutoTestExecution)
            .where(AutoTestExecution.id == payload["execution_id"])
            .values(status="infrastructure_error", error_category="worker_failure", finished_at=utc_now())
        )
    if job.task_type.startswith("ui_test."):
        if job.task_type == "ui_test.script_build" and payload.get("version_id"):
            db.execute(
                update(UITestScriptVersion)
                .where(UITestScriptVersion.id == payload["version_id"])
                .values(status="build_failed")
            )
            db.execute(
                update(UITestScriptBuild)
                .where(
                    UITestScriptBuild.script_version_id == payload["version_id"],
                    UITestScriptBuild.status == "building",
                )
                .values(status="build_failed", error_category="worker_failure", finished_at=utc_now())
            )
        if payload.get("scenario_id"):
            db.execute(
                update(UITestScenario)
                .where(UITestScenario.id == payload["scenario_id"])
                .values(status="generation_failed")
            )
        if payload.get("task_id") and job.task_type == "ui_test.notify":
            db.execute(
                update(UITestExecutionTask)
                .where(UITestExecutionTask.id == payload["task_id"])
                .values(notification_status="failed")
            )
        elif payload.get("task_id"):
            db.execute(
                update(UITestExecutionTask)
                .where(UITestExecutionTask.id == payload["task_id"])
                .values(status="infrastructure_error", notification_status="failed")
            )


def execute_job(db: Session, job: BackgroundJob) -> None:
    payload = job.payload or {}
    logger.info(f"Executing background job id={job.id} type={job.task_type} attempt={job.attempts}")

    if job.task_type == "document.index":
        from app.services.document_service import get_document_by_id, update_document_status
        from app.services.rag_service import rag_service

        document = get_document_by_id(db, int(payload["document_id"]))
        if not document:
            return
        update_document_status(db, document.id, "processing")
        from app.services.storage_service import materialize_document
        with materialize_document(document) as local_path:
            chunk_count = rag_service.process_and_index_document(
                file_path=local_path,
                file_type=document.file_type,
                document_id=document.id,
                document_name=document.original_name,
                category_name=document.category.name if document.category else None,
                db=db,
            )
        update_document_status(db, document.id, "completed", chunk_count=chunk_count)
        return

    if job.task_type == "document.preview.convert":
        from app.services.preview_conversion_service import convert_document_preview
        convert_document_preview(db, int(payload["document_id"]))
        return

    if job.task_type in {"wiki_note.index", "wiki_note.remove"}:
        from app.services.wiki_note_service import execute_note_index_job
        execute_note_index_job(db, int(payload["note_id"]), remove=job.task_type.endswith("remove"))
        return

    if job.task_type == "document.wiki":
        from app.services.wiki_service import generate_document_wiki
        from app.services.storage_service import materialize_document

        document = db.query(Document).filter(Document.id == int(payload["document_id"])).first()
        if not document:
            return
        with materialize_document(document) as local_path:
            generate_document_wiki(db, document.id, file_path=local_path)
        return

    if job.task_type == "testcase.outline_draft":
        from app.services.outline_draft_service import generate_outline_draft

        outline = db.get(TestCaseOutline, int(payload["outline_id"]))
        if not outline:
            return
        actor = db.get(User, job.created_by)
        if not actor or not actor.is_active:
            raise ValueError("大纲生成任务的创建用户不存在或已停用")
        generate_outline_draft(db, outline, actor, int(payload["revision"]), payload.get("model"))
        return

    if job.task_type == "testcase.generate":
        from app.services.rule_template_service import validate_rule_template_id
        from app.services.skill_service import validate_skill_ids
        from app.services.testcase_service import generate_test_cases_for_outline

        outline_id = int(payload["outline_id"])
        outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
        if not outline:
            return
        actor = db.query(User).filter(User.id == job.created_by).first()
        if not actor:
            raise ValueError("测试用例生成任务的创建用户不存在")
        validated_skill_ids = validate_skill_ids(db, actor, payload.get("skill_ids"))
        validated_rule_id = validate_rule_template_id(
            db, actor, payload.get("rule_template_id"), purpose="testcase"
        )
        generate_test_cases_for_outline(
            outline_id,
            outline.scenes or [],
            db,
            category_ids=outline.category_ids,
            rule_template_id=validated_rule_id,
            skill_ids=validated_skill_ids,
            experiment_id=outline.experiment_id,
            generation_version=outline.generation_version,
        )
        return

    if job.task_type == "testcase.agentic":
        from app.services.rule_template_service import validate_rule_template_id
        from app.services.skill_service import validate_skill_ids
        from app.services.agentic_service import generate_test_cases_agentic

        actor = db.query(User).filter(User.id == job.created_by).first()
        if not actor:
            raise ValueError("Agent 生成任务的创建用户不存在")
        validated_skill_ids = validate_skill_ids(db, actor, payload.get("skill_ids"))
        validated_rule_id = validate_rule_template_id(
            db, actor, payload.get("rule_template_id"), purpose="testcase"
        )

        generate_test_cases_agentic(
            outline_id=int(payload["outline_id"]),
            db=db,
            run_id=int(payload["run_id"]),
            category_ids=payload.get("category_ids"),
            rule_template_id=validated_rule_id,
            skill_ids=validated_skill_ids,
            skill_bindings=payload.get("skill_bindings"),
            count_override=payload.get("count_override"),
            experiment_id=payload.get("experiment_id"),
            generation_version=payload.get("generation_version"),
            max_review_rounds=int(payload.get("max_review_rounds", 1)),
            enable_planner=bool(payload.get("enable_planner", True)),
            enable_reviewer=bool(payload.get("enable_reviewer", True)),
            cancel_check=lambda: is_job_cancelled(db, job.id),
        )
        return

    if job.task_type == "auto_test.generate_project":
        from app.services.auto_test_service import generate_project_version

        version = generate_project_version(db, int(payload["version_id"]))
        if version.status == "failed":
            raise RuntimeError(version.error_message or "Auto-test project generation failed")
        return

    if job.task_type == "auto_test.execute_project":
        from app.services.auto_test_service import execute_api_test_task

        execute_api_test_task(db, int(payload["execution_id"]))
        return

    if job.task_type == "ui_test.generate":
        from app.services.ui_test_service import generate_scenario

        generate_scenario(
            db,
            int(payload["scenario_id"]),
            user_id=int(job.created_by),
            generator=payload.get("generator", "codex"),
            model=payload.get("model"),
        )
        return

    if job.task_type == "ui_test.run":
        from app.services.ui_test_service import execute_task

        execute_task(db, int(payload["task_id"]))
        return

    if job.task_type == "ui_test.script_build":
        from app.services.ui_script_service import build_script_version

        actor = db.query(User).filter(User.id == job.created_by).first()
        if not actor:
            raise ValueError("Script build creator is unavailable")
        build_script_version(db, int(payload["asset_id"]), int(payload["version_id"]), user=actor)
        return

    if job.task_type == "ui_test.script_run":
        from app.services.ui_script_service import execute_script_task

        execute_script_task(db, int(payload["task_id"]))
        return

    if job.task_type == "ui_test.notify":
        from app.services.ui_test_service import send_notification

        send_notification(db, int(payload["task_id"]))
        return

    raise ValueError(f"Unknown background job type: {job.task_type}")


def update_worker_heartbeat(db: Session, worker_id: str, *, started_at=None) -> None:
    heartbeat = db.query(WorkerHeartbeat).filter(WorkerHeartbeat.worker_id == worker_id).first()
    if not heartbeat:
        heartbeat = WorkerHeartbeat(
            worker_id=worker_id,
            started_at=started_at or utc_now(),
            last_seen_at=utc_now(),
        )
        db.add(heartbeat)
    else:
        heartbeat.last_seen_at = utc_now()
    db.commit()
