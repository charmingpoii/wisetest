import re
from typing import List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from app.core.dependencies import get_user_permissions
from app.db.models import TestCaseRuleTemplate, User


VALID_RULE_VISIBILITIES = {"private", "public", "system"}


def can_manage_system_templates(db: Session, current_user: User) -> bool:
    if current_user.is_superuser:
        return True
    permissions = get_user_permissions(db, current_user.id)
    return any(permission.code == "rule_template:manage_system" for permission in permissions)


def apply_rule_visibility_scope(query: Query, current_user: User, scope: str = "all") -> Query:
    if scope == "system":
        return query.filter(TestCaseRuleTemplate.visibility == "system")
    if scope == "personal":
        return query.filter(TestCaseRuleTemplate.created_by == current_user.id)
    if scope == "public":
        return query.filter(TestCaseRuleTemplate.visibility.in_(["public", "system"]))
    if current_user.is_superuser:
        return query
    return query.filter(
        or_(
            TestCaseRuleTemplate.visibility.in_(["public", "system"]),
            TestCaseRuleTemplate.created_by == current_user.id,
        )
    )


def can_access_rule_template(template: TestCaseRuleTemplate, current_user: User) -> bool:
    if template.visibility in {"public", "system"}:
        return True
    return template.visibility == "private" and (
        current_user.is_superuser or template.created_by == current_user.id
    )


def can_maintain_rule_template(
    db: Session,
    template: TestCaseRuleTemplate,
    current_user: User,
) -> bool:
    if template.is_builtin:
        return False
    if template.visibility == "system":
        return can_manage_system_templates(db, current_user)
    return current_user.is_superuser or template.created_by == current_user.id


def validate_rule_template_id(
    db: Session,
    current_user: User,
    template_id: Optional[int],
    *,
    purpose: Optional[str] = None,
) -> Optional[int]:
    if template_id is None:
        return None
    template = db.query(TestCaseRuleTemplate).filter(
        TestCaseRuleTemplate.id == template_id,
        TestCaseRuleTemplate.is_active == True,
    ).first()
    if not template or (purpose and template.purpose not in {purpose, "both"}):
        raise ValueError("规则模板不存在、已停用或不适用于当前用途")
    if not can_access_rule_template(template, current_user):
        raise ValueError("无权使用所选规则模板")
    return template.id

# 禁止包含破坏 JSON 输出格式的指令
FORBIDDEN_PATTERNS = [
    r'输出\s*(?:必须是|请使用|改为|采用)\s*(?:xml|yaml|txt|纯文本|markdown|excel|表格)',
    r'不要输出\s*json',
    r'忽略\s*json\s*格式',
    r'跳过\s*json',
    r'禁止输出\s*json',
]

# 建议规则模板包含的关键内容（仅用于警告，不强制）
SUGGESTED_KEYWORDS = [
    ("json", "建议在规则中说明输出为 JSON 数组格式"),
    ("用例", "建议规则中包含对用例数量或质量的约束"),
]


def validate_rule_template_content(content: str) -> Tuple[bool, str]:
    """宽松校验规则模板内容。

    仅检查：
    1. 内容非空
    2. 不包含破坏 JSON 输出格式的非法指令

    不再强制要求固定区块或顺序。

    Returns:
        (is_valid, error_message)
    """
    content = content.strip()
    if not content:
        return False, "模板内容不能为空"

    # 检查非法指令
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, content, re.IGNORECASE):
            return False, "模板内容包含非法指令，禁止破坏 JSON 输出格式"

    return True, ""


def check_template_size(content: str) -> Tuple[bool, str]:
    """检查规则模板体积。

    - > 50KB：拒绝，防止拖慢 LLM
    - > 20KB：警告，建议精简
    - <= 20KB：正常

    Returns:
        (is_valid, warning_or_error_message)
    """
    size = len(content.encode("utf-8"))
    if size > 50 * 1024:
        return False, f"模板文件过大（{size} 字节），超过 50KB 限制，请精简内容"
    if size > 20 * 1024:
        return True, f"模板文件较大（{size} 字节），建议控制在 20KB 以内"
    return True, ""


def get_template_warnings(content: str) -> List[str]:
    """获取非强制的优化建议，返回给前端提示用户。"""
    warnings: List[str] = []
    lower = content.lower()
    for keyword, msg in SUGGESTED_KEYWORDS:
        if keyword not in lower:
            warnings.append(msg)
    return warnings
