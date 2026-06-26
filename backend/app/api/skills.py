from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Form, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.dependencies import get_current_user, check_permission
from app.db.models import User, TestCaseSkill
from app.schemas.skill import SkillCreate, SkillUpdate, SkillOut, SkillList
from app.services.audit_service import log_audit

router = APIRouter(prefix="/skills", tags=["测试技能管理"])


@router.get("")
def list_skills(
    category: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取测试技能列表。默认只返回启用的技能。"""
    query = db.query(TestCaseSkill)
    if category:
        query = query.filter(TestCaseSkill.category == category)
    if not include_inactive:
        query = query.filter(TestCaseSkill.is_active == True)

    total = query.count()
    items = query.order_by(TestCaseSkill.category.asc(), TestCaseSkill.created_at.desc()).offset(skip).limit(limit).all()
    return {
        "code": 200,
        "data": SkillList(total=total, items=items).model_dump(),
    }


@router.get("/{skill_id}")
def get_skill(
    skill_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(check_permission("testcase:view"))
):
    """获取单个测试技能详情。"""
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="技能不存在")
    return {
        "code": 200,
        "data": SkillOut.model_validate(skill).model_dump(),
    }


@router.post("")
def create_skill(
    request: Request,
    name: str = Form(..., min_length=1, max_length=255),
    description: Optional[str] = Form(None),
    category: str = Form("general"),
    content: str = Form(..., min_length=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:create"))
):
    """创建测试技能。"""
    skill = TestCaseSkill(
        name=name,
        description=description,
        category=category,
        content=content,
        is_active=True,
        is_system=False,
        created_by=current_user.id,
    )
    db.add(skill)
    db.commit()
    db.refresh(skill)

    log_audit(
        db, current_user, "create", "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        detail={"category": category},
        request=request,
    )

    return {
        "code": 200,
        "message": "创建成功",
        "data": SkillOut.model_validate(skill).model_dump(),
    }


@router.put("/{skill_id}")
def update_skill(
    request: Request,
    skill_id: int,
    name: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    content: Optional[str] = Form(None),
    is_active: Optional[bool] = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("testcase:update"))
):
    """更新测试技能。系统内置技能不允许修改。"""
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="技能不存在")
    if skill.is_system:
        raise HTTPException(status_code=403, detail="系统内置技能不允许修改")

    if name is not None:
        skill.name = name
    if description is not None:
        skill.description = description
    if category is not None:
        skill.category = category
    if content is not None:
        skill.content = content
    if is_active is not None:
        skill.is_active = is_active

    db.commit()
    db.refresh(skill)

    log_audit(
        db, current_user, "update", "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        detail={"category": skill.category, "is_active": skill.is_active},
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
    current_user: User = Depends(check_permission("testcase:delete"))
):
    """删除（软删除）测试技能。系统内置技能不允许删除。"""
    skill = db.query(TestCaseSkill).filter(TestCaseSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="技能不存在")
    if skill.is_system:
        raise HTTPException(status_code=403, detail="系统内置技能不允许删除")

    skill.is_active = False
    db.commit()

    log_audit(
        db, current_user, "delete", "skill",
        resource_id=skill.id,
        resource_name=skill.name,
        request=request,
    )

    return {
        "code": 200,
        "message": "删除成功",
    }
