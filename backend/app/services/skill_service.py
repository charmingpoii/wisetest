from typing import Iterable, List

from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from app.core.dependencies import get_user_permissions
from app.db.models import TestCaseSkill, User


VALID_SKILL_VISIBILITIES = {"private", "public", "system"}


def can_manage_system_skills(db: Session, current_user: User) -> bool:
    if current_user.is_superuser:
        return True
    permissions = get_user_permissions(db, current_user.id)
    return any(permission.code == "skill:manage_system" for permission in permissions)


def apply_skill_visibility_scope(
    query: Query,
    db: Session,
    current_user: User,
    scope: str = "all",
) -> Query:
    if scope == "system":
        return query.filter(TestCaseSkill.visibility == "system")
    if scope == "personal":
        return query.filter(TestCaseSkill.created_by == current_user.id)
    if scope == "public":
        return query.filter(TestCaseSkill.visibility.in_(["public", "system"]))
    if current_user.is_superuser:
        return query

    clauses = [
        TestCaseSkill.visibility == "public",
        TestCaseSkill.visibility == "system",
        TestCaseSkill.created_by == current_user.id,
    ]
    return query.filter(or_(*clauses))


def can_access_skill(db: Session, skill: TestCaseSkill, current_user: User) -> bool:
    if skill.visibility == "system":
        return True
    if skill.visibility == "private":
        return skill.created_by == current_user.id or current_user.is_superuser
    return skill.visibility == "public"


def can_maintain_skill(db: Session, skill: TestCaseSkill, current_user: User) -> bool:
    if skill.is_builtin:
        return False
    if skill.visibility == "system":
        return can_manage_system_skills(db, current_user)
    return current_user.is_superuser or skill.created_by == current_user.id


def validate_skill_ids(
    db: Session,
    current_user: User,
    skill_ids: Iterable[int] | None,
) -> List[int]:
    if not skill_ids:
        return []

    normalized: List[int] = []
    for value in skill_ids:
        if isinstance(value, bool):
            raise ValueError("测试技能 ID 必须是整数")
        try:
            skill_id = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("测试技能 ID 必须是整数") from exc
        if skill_id <= 0:
            raise ValueError("测试技能 ID 必须是正整数")
        if skill_id not in normalized:
            normalized.append(skill_id)

    skills = (
        db.query(TestCaseSkill)
        .filter(TestCaseSkill.id.in_(normalized), TestCaseSkill.is_active == True)
        .all()
    )
    by_id = {skill.id: skill for skill in skills}
    if any(
        skill_id not in by_id or not can_access_skill(db, by_id[skill_id], current_user)
        for skill_id in normalized
    ):
        raise ValueError("包含不存在、已停用或无权使用的测试技能")
    return normalized
