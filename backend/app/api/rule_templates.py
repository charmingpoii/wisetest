import os
import shutil
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission, get_user_permissions
from app.core.config import settings
from app.db.models import User, TestCaseRuleTemplate
from app.schemas.rule_template import (
    RuleTemplateOut,
    RuleTemplateCreate,
    RuleTemplateUpdate,
    RuleTemplateList,
    SetDefaultTemplateRequest,
)
from app.services.rule_template_service import validate_rule_template_content, check_template_size
from app.services.audit_service import log_audit

router = APIRouter(prefix="/rule-templates", tags=["规则模板管理"])


ALLOWED_TEMPLATE_EXTENSIONS = {".md", ".markdown"}
MAX_TEMPLATE_SIZE = 5 * 1024 * 1024  # 5MB


def _save_template_file(upload_file: UploadFile) -> tuple:
    """保存上传的规则模板文件，返回 (original_name, file_path, file_size)。"""
    ext = os.path.splitext(upload_file.filename)[1].lower()
    if ext not in ALLOWED_TEMPLATE_EXTENSIONS:
        raise ValueError(f"仅支持 Markdown 格式: {ext}")

    upload_file.file.seek(0, 2)
    size = upload_file.file.tell()
    upload_file.file.seek(0)

    if size > MAX_TEMPLATE_SIZE:
        raise ValueError("模板文件大小不能超过 5MB")

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    filename = f"rule_template_{os.urandom(4).hex()}_{upload_file.filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, filename)

    with open(file_path, "wb") as f:
        shutil.copyfileobj(upload_file.file, f)

    return upload_file.filename, file_path, size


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


def _can_access_template(template: TestCaseRuleTemplate, current_user: User) -> bool:
    """判断当前用户是否有权访问该模板。"""
    if template.visibility == "private" and template.created_by != current_user.id and not current_user.is_superuser:
        return False
    return True


def _can_manage_system_templates(db: Session, current_user: User) -> bool:
    """判断当前用户是否有权管理系统模板。"""
    if current_user.is_superuser:
        return True
    perms = get_user_permissions(db, current_user.id)
    return any(p.code == "rule_template:manage_system" for p in perms)


@router.post("")
def create_template(
    request: Request,
    name: str = Form(..., min_length=1, max_length=255),
    description: Optional[str] = Form(None),
    visibility: str = Form("private"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create")),
):
    """上传并创建规则模板。"""
    if visibility not in ("private", "public", "system"):
        raise HTTPException(status_code=400, detail="visibility 只能是 private、public 或 system")

    # 只有具备 manage_system 权限的用户能创建系统级模板
    if visibility == "system" and not _can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权创建系统级模板")

    try:
        original_name, file_path, size = _save_template_file(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        content = _read_and_validate_template(file_path)
    except ValueError as e:
        try:
            os.remove(file_path)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=str(e))

    template = TestCaseRuleTemplate(
        name=name,
        description=description,
        file_name=original_name,
        file_path=file_path,
        file_size=size,
        content=content,
        visibility=visibility,
        created_by=current_user.id,
        is_active=True,
    )
    db.add(template)
    db.commit()
    db.refresh(template)

    log_audit(
        db, current_user, "create", "rule_template",
        resource_id=template.id,
        resource_name=template.name,
        detail={"visibility": template.visibility},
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

    can_manage_system = _can_manage_system_templates(db, current_user)

    if scope == "system":
        if not can_manage_system:
            return {"code": 200, "data": {"total": 0, "items": []}}
        query = query.filter(TestCaseRuleTemplate.visibility == "system")
    elif scope == "personal":
        query = query.filter(TestCaseRuleTemplate.created_by == current_user.id)
    elif scope == "public":
        # public 范围包含有权限者可见的 system + 所有 public
        if can_manage_system:
            query = query.filter(TestCaseRuleTemplate.visibility.in_(["system", "public"]))
        else:
            query = query.filter(TestCaseRuleTemplate.visibility == "public")
    else:  # all
        if can_manage_system:
            query = query.filter(
                (TestCaseRuleTemplate.visibility == "system")
                | (TestCaseRuleTemplate.visibility == "public")
                | (TestCaseRuleTemplate.created_by == current_user.id)
            )
        else:
            query = query.filter(
                (TestCaseRuleTemplate.visibility == "public")
                | (TestCaseRuleTemplate.created_by == current_user.id)
            )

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

    if template.visibility == "system" and not _can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权查看该系统模板")

    if not _can_access_template(template, current_user):
        raise HTTPException(status_code=403, detail="无权查看该模板")

    return {
        "code": 200,
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }


@router.put("/{template_id}")
def update_template(
    request: Request,
    template_id: int,
    name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    visibility: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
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

    if template.visibility == "system" and not _can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权修改该系统模板")

    if template.created_by != current_user.id and not _can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权修改该模板")

    before = {"name": template.name, "description": template.description, "visibility": template.visibility}

    if name is not None:
        template.name = name
    if description is not None:
        template.description = description
    if visibility is not None:
        if visibility not in ("private", "public", "system"):
            raise HTTPException(status_code=400, detail="visibility 只能是 private、public 或 system")
        if visibility == "system" and not _can_manage_system_templates(db, current_user):
            raise HTTPException(status_code=403, detail="无权将模板设为系统级")
        template.visibility = visibility

    if file:
        try:
            original_name, file_path, size = _save_template_file(file)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        try:
            content = _read_and_validate_template(file_path)
        except ValueError as e:
            try:
                os.remove(file_path)
            except Exception:
                pass
            raise HTTPException(status_code=400, detail=str(e))

        # 删除旧文件
        if template.file_path and os.path.exists(template.file_path):
            try:
                os.remove(template.file_path)
            except Exception:
                pass

        template.file_name = original_name
        template.file_path = file_path
        template.file_size = size
        template.content = content

    db.commit()
    db.refresh(template)

    after = {"name": template.name, "description": template.description, "visibility": template.visibility}
    log_audit(
        db, current_user, "update", "rule_template",
        resource_id=template.id,
        resource_name=template.name,
        detail={"before": before, "after": after},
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

    if template.visibility == "system" and not _can_manage_system_templates(db, current_user):
        raise HTTPException(status_code=403, detail="无权删除该系统模板")

    if template.created_by != current_user.id and not _can_manage_system_templates(db, current_user):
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
        if template.visibility == "private" and template.created_by != current_user.id:
            raise HTTPException(status_code=403, detail="不能将他人的私有模板设为默认")
        if template.visibility == "system" and not _can_manage_system_templates(db, current_user):
            raise HTTPException(status_code=403, detail="不能将系统模板设为默认")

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

    return {
        "code": 200,
        "data": RuleTemplateOut.model_validate(template).model_dump(),
    }
