import os
import json
from io import BytesIO
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.core.config import settings
from app.core.uploads import save_managed_upload
from app.db.models import User, TestCaseRuleTemplate
from app.schemas.rule_template import (
    RuleTemplateOut,
    RuleTemplateCreate,
    RuleTemplateUpdate,
    RuleTemplateList,
    SetDefaultTemplateRequest,
)
from app.services.rule_template_service import (
    VALID_RULE_VISIBILITIES,
    apply_rule_visibility_scope,
    can_access_rule_template,
    can_maintain_rule_template,
    can_manage_system_templates,
    check_template_size,
    validate_rule_template_content,
)
from app.services.audit_service import log_audit
from app.services.content_audit import content_change_detail
from app.services.testcase_execution_config import execution_config_from_content, normalize_rule_config

router = APIRouter(prefix="/rule-templates", tags=["规则模板管理"])


ALLOWED_TEMPLATE_EXTENSIONS = {".md", ".markdown"}
MAX_TEMPLATE_SIZE = 5 * 1024 * 1024  # 5MB
VALID_PURPOSES = {"testcase", "api_automation", "both"}


def _save_template_file(upload_file: UploadFile) -> tuple:
    """保存上传的规则模板文件，返回 (original_name, file_path, file_size)。"""
    original_name, _, file_path, size = save_managed_upload(
        upload_file.file,
        upload_file.filename,
        allowed_extensions=ALLOWED_TEMPLATE_EXTENSIONS,
        max_size=MAX_TEMPLATE_SIZE,
        prefix="rule_template_",
    )
    return original_name, file_path, size


def _read_and_validate_template(file_path: str) -> str:
    """读取并校验模板文件内容。"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        raise ValueError(f"读取模板文件失败: {e}")

    is_valid, error_msg = validate_rule_template_content(content)
    if not is_valid:
        raise ValueError(f"模板格式校验失败: {error_msg}")

    size_ok, size_msg = check_template_size(content)
    if not size_ok:
        raise ValueError(size_msg)

    return content


def _validate_template_content(content: str) -> str:
    is_valid, error_msg = validate_rule_template_content(content)
    if not is_valid:
        raise ValueError(f"模板格式校验失败: {error_msg}")
    size_ok, size_msg = check_template_size(content)
    if not size_ok:
        raise ValueError(size_msg)
    return content


def _save_template_content(name: str, content: str) -> tuple[str, str, int]:
    validated = _validate_template_content(content)
    original_name, _, file_path, size = save_managed_upload(
        BytesIO(validated.encode("utf-8")),
        f"{name}.md",
        allowed_extensions=ALLOWED_TEMPLATE_EXTENSIONS,
        max_size=50 * 1024,
        prefix="rule_template_",
    )
    return original_name, file_path, size


def _remove_file_quietly(file_path: Optional[str]) -> None:
    if not file_path:
        return
    try:
        candidate = Path(file_path).resolve()
        upload_root = Path(settings.UPLOAD_DIR).resolve()
        if candidate == upload_root or upload_root not in candidate.parents:
            return
        candidate.unlink(missing_ok=True)
    except OSError:
        pass


@router.post("")
async def create_template(
    request: Request,
    name: str = Form(..., min_length=1, max_length=255),
    description: Optional[str] = Form(None),
    visibility: str = Form("private"),
    purpose: str = Form("testcase"),
    file: Optional[UploadFile] = File(None),
    content: Optional[str] = Form(None),
    execution_config: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create")),
):
    """上传并创建规则模板。"""
    if visibility not in VALID_RULE_VISIBILITIES:
        raise HTTPException(status_code=400, detail="visibility 只能是 private、public 或 system")
    if purpose not in VALID_PURPOSES:
        raise HTTPException(status_code=400, detail="purpose 只能是 testcase、api_automation 或 both")
    raw_form = await request.form()
    content_supplied = "content" in raw_form
    if int(file is not None) + int(content_supplied) != 1:
        raise HTTPException(status_code=400, detail="file 与 content 必须且只能提供一种")

    # 只有具备 manage_system 权限的用户能创建系统级模板
    if visibility == "system" and not can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权创建系统级模板")

    try:
        if file is not None:
            original_name, file_path, size = _save_template_file(file)
            template_content = _read_and_validate_template(file_path)
        else:
            raw_content = raw_form.get("content")
            template_content = str(raw_content) if raw_content is not None else ""
            original_name, file_path, size = _save_template_content(name, template_content)
        frontmatter_config, _ = execution_config_from_content(template_content, "rule")
        parsed_config = normalize_rule_config(json.loads(execution_config)) if execution_config else frontmatter_config
    except ValueError as e:
        if "file_path" in locals():
            _remove_file_quietly(file_path)
        raise HTTPException(status_code=400, detail=str(e))

    template = TestCaseRuleTemplate(
        name=name,
        description=description,
        file_name=original_name,
        file_path=file_path,
        file_size=size,
        content=template_content,
        execution_config=parsed_config,
        config_version=1,
        visibility=visibility,
        purpose=purpose,
        created_by=current_user.id,
        is_active=True,
    )
    db.add(template)
    try:
        db.commit()
    except Exception:
        db.rollback()
        _remove_file_quietly(file_path)
        raise
    db.refresh(template)

    log_audit(
        db, current_user, "create", "rule_template",
        resource_id=template.id,
        resource_name=template.name,
        detail={
            "visibility": template.visibility,
            "content_change": content_change_detail(None, template.content),
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "创建成功",
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }


@router.get("")
def list_templates(
    scope: str = Query("all"),
    purpose: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view")),
):
    """获取规则模板列表。

    scope:
    - all: 系统模板 + 公开模板 + 当前用户的私有模板
    - system: 仅系统模板
    - personal: 仅当前用户的模板
    - public: 所有公开模板（含 system 和 public）
    """
    query = db.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.is_active == True)
    if purpose:
        if purpose not in VALID_PURPOSES:
            raise HTTPException(status_code=400, detail="purpose 参数无效")
        query = query.filter(TestCaseRuleTemplate.purpose.in_([purpose, "both"]))

    if scope not in {"all", "system", "personal", "public"}:
        raise HTTPException(status_code=400, detail="scope 只能是 all、system、personal 或 public")
    query = apply_rule_visibility_scope(query, current_user, scope)

    total = query.count()
    items = query.order_by(TestCaseRuleTemplate.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [RuleTemplateOut.model_validate(t).model_dump() for t in items],
        },
    }


@router.get("/sample")
def download_sample_template():
    """下载标准规则模板文件（系统默认模板），供用户参考格式。"""
    rules_path = settings.TEST_CASE_RULES_PATH
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            content = f.read()
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="标准模板文件不存在")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取标准模板失败: {str(e)}")

    return PlainTextResponse(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ai_test_case_rules_sample.md"'},
    )


@router.get("/{template_id}")
def get_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view")),
):
    """获取模板详情（含内容）。"""
    template = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == template_id,
        TestCaseRuleTemplate.is_active == True,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="模板不存在")

    if not can_access_rule_template(template, current_user):
        raise HTTPException(status_code=403, detail="无权查看该模板")

    return {
        "code": 200,
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }


@router.put("/{template_id}")
async def update_template(
    request: Request,
    template_id: int,
    name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    visibility: Optional[str] = Form(None),
    purpose: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    content: Optional[str] = Form(None),
    execution_config: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update")),
):
    """更新模板信息或重新上传文件。"""
    template = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == template_id,
        TestCaseRuleTemplate.is_active == True,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="模板不存在")
    if template.is_builtin:
        raise HTTPException(status_code=403, detail="系统内置规则不可修改，请复制后编辑")
    if not can_maintain_rule_template(db, template, current_user):
        raise HTTPException(status_code=403, detail="无权修改该模板")
    if purpose is not None and purpose not in VALID_PURPOSES:
        raise HTTPException(status_code=400, detail="purpose 只能是 testcase、api_automation 或 both")

    raw_form = await request.form()
    content_supplied = "content" in raw_form
    if file is not None and content_supplied:
        raise HTTPException(status_code=400, detail="file 与 content 最多提供一种")
    before_content = template.content
    before = {
        "name": template.name,
        "description": template.description,
        "visibility": template.visibility,
        "purpose": template.purpose,
    }
    old_file_path = template.file_path
    new_file_path: Optional[str] = None

    if name is not None:
        template.name = name
    if "description" in raw_form:
        raw_description = raw_form.get("description")
        template.description = str(raw_description) if raw_description is not None else ""
    if visibility is not None:
        if visibility not in VALID_RULE_VISIBILITIES:
            raise HTTPException(status_code=400, detail="visibility 只能是 private、public 或 system")
        if visibility == "system" and not can_manage_system_templates(db, current_user):
            raise HTTPException(status_code=403, detail="无权将模板设为系统级")
        template.visibility = visibility
    if purpose is not None:
        template.purpose = purpose

    parsed_config = None
    if file is not None or content_supplied:
        try:
            if file is not None:
                original_name, new_file_path, size = _save_template_file(file)
                template_content = _read_and_validate_template(new_file_path)
            else:
                raw_content = raw_form.get("content")
                template_content = str(raw_content) if raw_content is not None else ""
                original_name, new_file_path, size = _save_template_content(template.name, template_content)
        except ValueError as e:
            db.rollback()
            _remove_file_quietly(new_file_path)
            raise HTTPException(status_code=400, detail=str(e))

        template.file_name = original_name
        template.file_path = new_file_path
        template.file_size = size
        template.content = template_content
        parsed_config, _ = execution_config_from_content(template_content, "rule")
    if execution_config is not None:
        try:
            parsed_config = normalize_rule_config(json.loads(execution_config))
        except (json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"execution_config invalid: {exc}") from exc
    if parsed_config is not None:
        template.execution_config = parsed_config
        template.config_version = 1

    try:
        db.commit()
    except Exception:
        db.rollback()
        _remove_file_quietly(new_file_path)
        raise

    if new_file_path and old_file_path != new_file_path:
        _remove_file_quietly(old_file_path)
    db.refresh(template)

    after = {
        "name": template.name,
        "description": template.description,
        "visibility": template.visibility,
        "purpose": template.purpose,
    }
    log_audit(
        db, current_user, "update", "rule_template",
        resource_id=template.id,
        resource_name=template.name,
        detail={
            "before": before,
            "after": after,
            "content_change": content_change_detail(before_content, template.content),
        },
        request=request,
    )

    return {
        "code": 200,
        "message": "更新成功",
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }


@router.delete("/{template_id}")
def delete_template(
    request: Request,
    template_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:delete")),
):
    """删除模板（软删除）。"""
    template = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == template_id,
        TestCaseRuleTemplate.is_active == True,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="模板不存在")
    if template.is_builtin:
        raise HTTPException(status_code=403, detail="系统内置规则不可删除，请复制后编辑")
    if not can_maintain_rule_template(db, template, current_user):
        raise HTTPException(status_code=403, detail="无权删除该模板")

    template.is_active = False
    db.commit()

    log_audit(
        db, current_user, "delete", "rule_template",
        resource_id=template.id,
        resource_name=template.name,
        detail={"visibility": template.visibility},
        request=request,
    )

    return {"code": 200, "message": "删除成功"}


@router.post("/set-default")
def set_default_template(
    req: SetDefaultTemplateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update")),
):
    """设置当前用户的默认规则模板。"""
    if req.template_id is not None:
        template = db.query(TestCaseRuleTemplate).filter(
            TestCaseRuleTemplate.id == req.template_id,
            TestCaseRuleTemplate.is_active == True,
        ).first()
        if not template:
            raise HTTPException(status_code=404, detail="模板不存在")
        if not can_access_rule_template(template, current_user):
            raise HTTPException(status_code=403, detail="无权使用所选规则模板")

    current_user.default_rule_template_id = req.template_id
    db.commit()
    return {"code": 200, "message": "设置成功"}


@router.get("/my/default")
def get_my_default_template(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取当前用户的默认模板信息。"""
    if not current_user.default_rule_template_id:
        return {"code": 200, "data": None}

    template = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == current_user.default_rule_template_id,
        TestCaseRuleTemplate.is_active == True,
    ).first()
    if not template:
        return {"code": 200, "data": None}
    if not can_access_rule_template(template, current_user):
        return {"code": 200, "data": None}

    return {
        "code": 200,
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }
