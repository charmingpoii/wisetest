import re
from typing import Tuple, List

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
