import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.db.models import User, AutoTestReport
from app.schemas.auto_test import (
    AutoTestReportOut,
    AutoTestReportList,
    GenerateFromOpenAPIRequest,
)
from app.services.auto_test_service import (
    create_auto_test_report,
    run_auto_test_report,
    delete_auto_test_report,
)
from app.services.audit_service import log_audit

router = APIRouter(prefix="/auto-tests", tags=["自动化测试"])


def _save_uploaded_json(file: UploadFile) -> tuple[str, str]:
    """Save uploaded OpenAPI JSON file and return (filename, file_path)."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext != ".json":
        raise ValueError("仅支持上传 .json 格式的 OpenAPI 文档")

    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)

    filename = f"openapi_{uuid.uuid4().hex}.json"
    file_path = upload_dir / filename
    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return filename, str(file_path)


@router.get("")
def list_reports(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    """List auto-test reports."""
    query = db.query(AutoTestReport).order_by(AutoTestReport.created_at.desc())
    total = query.count()
    items = query.offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": AutoTestReportList(
            total=total,
            items=[AutoTestReportOut.model_validate(r) for r in items],
        ).model_dump(),
    }


@router.post("/from-openapi")
def generate_from_openapi(
    request: Request,
    body: GenerateFromOpenAPIRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    """Create a report and generate tests from an OpenAPI URL."""
    if not body.openapi_url:
        raise HTTPException(status_code=400, detail="openapi_url 不能为空")

    name = body.name or f"OpenAPI 测试报告 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    report = create_auto_test_report(
        db,
        name=name,
        source="openapi.json",
        source_path=body.openapi_url,
        user_id=current_user.id,
    )

    log_audit(
        db, current_user, "create", "auto_test",
        resource_id=report.id,
        resource_name=report.name,
        detail={"source": report.source, "source_path": report.source_path},
        request=request,
    )

    # Run synchronously for now; can be moved to background task later.
    report = run_auto_test_report(db, report.id)

    return {"code": 200, "message": "报告生成完成", "data": AutoTestReportOut.model_validate(report).model_dump()}


@router.post("/from-upload")
def generate_from_upload(
    request: Request,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    """Upload an OpenAPI JSON file and generate tests."""
    try:
        filename, file_path = _save_uploaded_json(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    report_name = name or f"上传测试报告 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    report = create_auto_test_report(
        db,
        name=report_name,
        source="openapi.json",
        source_path=file_path,
        user_id=current_user.id,
    )

    log_audit(
        db, current_user, "create", "auto_test",
        resource_id=report.id,
        resource_name=report.name,
        detail={"source": report.source, "source_path": report.source_path, "filename": filename},
        request=request,
    )

    report = run_auto_test_report(db, report.id)
    return {"code": 200, "message": "报告生成完成", "data": AutoTestReportOut.model_validate(report).model_dump()}


@router.post("/{report_id}/run")
def rerun_report(
    request: Request,
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:execute")),
):
    """Re-run an existing report."""
    report = run_auto_test_report(db, report_id)

    log_audit(
        db, current_user, "update", "auto_test",
        resource_id=report.id,
        resource_name=report.name,
        detail={"operation": "rerun", "status": report.status},
        request=request,
    )

    return {"code": 200, "data": AutoTestReportOut.model_validate(report).model_dump()}


@router.get("/{report_id}")
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    """Get report metadata."""
    report = db.query(AutoTestReport).filter(AutoTestReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    return {"code": 200, "data": AutoTestReportOut.model_validate(report).model_dump()}


@router.get("/{report_id}/download")
def download_report(
    report_id: int,
    format: str = "html",
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("auto_test:view")),
):
    """Download report file (html or md)."""
    report = db.query(AutoTestReport).filter(AutoTestReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")

    path = report.report_path if format == "html" else report.report_md_path
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=400, detail="报告文件不存在")

    media_type = "text/html" if format == "html" else "text/markdown"
    filename = f"{report.name}.{format}"
    return FileResponse(path, media_type=media_type, filename=filename)


@router.delete("/{report_id}")
def delete_report(
    request: Request,
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("auto_test:delete")),
):
    """Delete a report and its generated files."""
    if delete_auto_test_report(db, report_id):
        log_audit(
            db, current_user, "delete", "auto_test",
            resource_id=report_id,
            resource_name="自动化测试报告",
            request=request,
        )
        return {"code": 200, "message": "删除成功"}
    raise HTTPException(status_code=404, detail="报告不存在")
