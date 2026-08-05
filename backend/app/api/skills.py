import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import check_permission
from app.db.models import TestCaseSkill, User
from app.db.session import get_db
from app.schemas.skill import SkillList, SkillOut
from app.services.audit_service import log_audit
from app.services.content_audit import content_change_detail
from app.services.testcase_execution_config import execution_config_from_content, normalize_skill_config
from app.services.skill_service import (
    VALID_SKILL_VISIBILITIES,
    apply_skill_visibility_scope,
    can_access_skill,
    can_maintain_skill,
    can_manage_system_skills,
)

router = APIRouter(prefix="/skills", tags=["测试技能管理"])
VALID_PURPOSES = {"testcase", "api_automation", "both"}
SKILL_TEMPLATE_FILES = {
    "general": "general.md",
    "api": "api.md",
    "ui": "ui.md",
    "security": "security.md",
}


def _validate_visibility(visibility: str) -> None:
    if visibility not in VALID_SKILL_VISIBILITIES:
        raise HTTPException(status_code=400, detail="visibility 只能是 private、public 或 system")


@router.get("")
def list_skills(
    category: Optional[str] = Query(None),
    purpose: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
    scope: str = Query("all"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view")),
):
    """获取当前用户可见的测试技能列表。"""
    if scope not in {"all", "system", "personal", "public"}:
        raise HTTPException(status_code=400, detail="scope 只能是 all、system、personal 或 public")

    query = db.query(TestCaseSkill)
    query = apply_skill_visibility_scope(query, db, current_user, scope)
    if purpose:
        if purpose not in VALID_PURPOSES:
            raise HTTPException(status_code=400, detail="purpose 参数无效")
        query = query.filter(TestCaseSkill.purpose.in_([purpose, "both"]))
    if category:
        query = query.filter(TestCaseSkill.category == category)
    if not include_inactive:
        query = query.filter(TestCaseSkill.is_active == True)

    total = query.count()
    items = (
        query.order_by(TestCaseSkill.category.asc(), TestCaseSkill.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {"code": 200, "data": SkillList(total=total, items=items).model_dump()}


@router.get("/samples/{category}")
def download_skill_sample(category: str):
    """Download an import-ready, executable Skill Markdown template."""
    file_name = SKILL_TEMPLATE_FILES.get(category)
    if not file_name:
        raise HTTPException(status_code=404, detail="Skill template category does not exist")
    template_path = Path(settings.PROJECT_ROOT) / ".ai" / "skills" / "test-case" / file_name
    try:
        content = template_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Skill template file does not exist") from exc
    return PlainTextResponse(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="testcase-skill-{file_name}"'},
    )


@router.get("/{skill_id}")
def get_skill(
    skill_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:view")),
):
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill or not skill.is_active:
        raise HTTPException(status_code=404, detail="技能不存在")
    if not can_access_skill(db, skill, current_user):
        raise HTTPException(status_code=403, detail="无权查看该技能")
    return {"code": 200, "data": SkillOut.model_validate(skill).model_dump()}


@router.post("")
def create_skill(
    request: Request,
    name: str = Form(..., min_length=1, max_length=255),
    description: Optional[str] = Form(None, max_length=500),
    category: str = Form("general"),
    content: str = Form(..., min_length=1, max_length=10000),
    visibility: str = Form("private"),
    purpose: str = Form("testcase"),
    execution_config: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create")),
):
    _validate_visibility(visibility)
    if purpose not in VALID_PURPOSES:
        raise HTTPException(status_code=400, detail="purpose 只能是 testcase、api_automation 或 both")
    if visibility == "system" and not can_manage_system_skills(db, current_user):
        raise HTTPException(status_code=403, detail="无权创建系统级技能")

    try:
        frontmatter_config, _ = execution_config_from_content(content, "skill")
        parsed_config = normalize_skill_config(json.loads(execution_config)) if execution_config else frontmatter_config
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"execution_config invalid: {exc}") from exc
    skill = TestCaseSkill(
        name=name,
        description=description,
        category=category,
        content=content,
        execution_config=parsed_config,
        config_version=1,
        visibility=visibility,
        purpose=purpose,
        is_active=True,
        is_system=visibility == "system",
        created_by=current_user.id,
    )
    db.add(skill)
    db.commit()
    db.refresh(skill)

    log_audit(
        db,
        current_user,
        "create",
        "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        detail={
            "category": category,
            "visibility": visibility,
            "content_change": content_change_detail(None, skill.content),
        },
        request=request,
    )
    return {
        "code": 200,
        "message": "创建成功",
        "data": SkillOut.model_validate(skill).model_dump(),
    }


@router.put("/{skill_id}")
async def update_skill(
    request: Request,
    skill_id: int,
    name: Optional[str] = Form(None, min_length=1, max_length=255),
    description: Optional[str] = Form(None, max_length=500),
    category: Optional[str] = Form(None),
    content: Optional[str] = Form(None, min_length=1, max_length=10000),
    visibility: Optional[str] = Form(None),
    purpose: Optional[str] = Form(None),
    is_active: Optional[bool] = Form(None),
    execution_config: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update")),
):
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="技能不存在")
    if skill.is_builtin:
        raise HTTPException(status_code=403, detail="系统内置技能不可修改，请复制后编辑")

    can_manage_system = can_manage_system_skills(db, current_user)
    if not can_maintain_skill(db, skill, current_user):
        raise HTTPException(status_code=403, detail="无权修改该技能")
    if visibility is not None:
        _validate_visibility(visibility)
        if visibility == "system" and not can_manage_system:
            raise HTTPException(status_code=403, detail="无权将技能设为系统级")
    if purpose is not None and purpose not in VALID_PURPOSES:
        raise HTTPException(status_code=400, detail="purpose 只能是 testcase、api_automation 或 both")

    raw_form = await request.form()
    before_content = skill.content
    before = {
        "name": skill.name,
        "description": skill.description,
        "category": skill.category,
        "visibility": skill.visibility,
        "purpose": skill.purpose,
        "is_active": skill.is_active,
    }
    if name is not None:
        skill.name = name
    if "description" in raw_form:
        raw_description = raw_form.get("description")
        skill.description = str(raw_description) if raw_description is not None else ""
    if category is not None:
        skill.category = category
    if content is not None:
        skill.content = content
        try:
            skill.execution_config, _ = execution_config_from_content(content, "skill")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"execution_config invalid: {exc}") from exc
    if execution_config is not None:
        try:
            skill.execution_config = normalize_skill_config(json.loads(execution_config))
        except (json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"execution_config invalid: {exc}") from exc
        skill.config_version = 1
    if visibility is not None:
        skill.visibility = visibility
        skill.is_system = visibility == "system"
    if purpose is not None:
        skill.purpose = purpose
    if is_active is not None:
        skill.is_active = is_active

    db.commit()
    db.refresh(skill)
    log_audit(
        db,
        current_user,
        "update",
        "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        detail={
            "before": before,
            "after": {
                "name": skill.name,
                "description": skill.description,
                "category": skill.category,
                "visibility": skill.visibility,
                "purpose": skill.purpose,
                "is_active": skill.is_active,
            },
            "content_change": content_change_detail(before_content, skill.content),
        },
        request=request,
    )
    return {
        "code": 200,
        "message": "更新成功",
        "data": SkillOut.model_validate(skill).model_dump(),
    }


@router.delete("/{skill_id}")
def delete_skill(
    request: Request,
    skill_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:delete")),
):
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="技能不存在")
    if skill.is_builtin:
        raise HTTPException(status_code=403, detail="系统内置技能不可删除，请复制后编辑")

    if not can_maintain_skill(db, skill, current_user):
        raise HTTPException(status_code=403, detail="无权删除该技能")

    skill.is_active = False
    db.commit()
    log_audit(
        db,
        current_user,
        "delete",
        "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        detail={"visibility": skill.visibility},
        request=request,
    )
    return {"code": 200, "message": "删除成功"}
