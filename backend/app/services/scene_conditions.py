"""Deterministic scene predicate evaluation shared by Skill matching and Planner."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from pydantic import BaseModel


class ConditionFact(BaseModel):
    """A traceable result for one scene applicability predicate."""

    predicate: str
    matched: bool
    matched_by: str  # rule / llm / fallback
    evidence: str


KNOWN_PREDICATES = {
    "always",
    "has_boundary_input",
    "has_classifiable_input",
    "has_state_change",
    "has_multiple_independent_factors",
    "has_auth_or_roles",
    "has_input_or_resource_limit",
}

_KEYWORDS = {
    "has_boundary_input": (
        "边界", "最大", "最小", "上限", "下限", "长度", "范围", "阈值",
        "boundary", "maximum", "minimum", "max length", "min length", "limit",
    ),
    "has_classifiable_input": (
        "输入", "参数", "字段", "格式", "类型", "校验", "枚举", "表单",
        "input", "parameter", "field", "format", "validate", "enum", "form",
    ),
    "has_state_change": (
        "状态", "流转", "审批", "提交", "取消", "启用", "禁用", "创建", "删除",
        "state", "transition", "approve", "submit", "cancel", "enable", "disable", "create", "delete",
    ),
    "has_multiple_independent_factors": (
        "组合", "多个", "多种", "同时", "以及", "角色和", "参数和",
        "combination", "multiple", "several", " and ", "factors",
    ),
    "has_auth_or_roles": (
        "权限", "角色", "鉴权", "登录", "认证", "授权", "管理员", "用户",
        "permission", "role", "auth", "login", "administrator", "user",
    ),
    "has_input_or_resource_limit": (
        "输入", "参数", "容量", "限额", "配额", "并发", "资源", "长度", "数量",
        "input", "parameter", "capacity", "quota", "concurrency", "resource", "length", "count",
    ),
}


def scene_text(scene: Dict[str, Any]) -> str:
    return " ".join(
        str(scene.get(key, ""))
        for key in ("scene", "requirement", "module", "scene_type", "description")
    ).strip()


def deterministic_condition(
    scene: Dict[str, Any],
    predicate: str,
) -> Optional[ConditionFact]:
    """Return a rule decision, or ``None`` when Planner must decide semantically."""
    predicate = str(predicate or "always")
    if predicate == "always":
        return ConditionFact(
            predicate=predicate,
            matched=True,
            matched_by="rule",
            evidence="apply_when=always",
        )
    if predicate not in KNOWN_PREDICATES:
        return ConditionFact(
            predicate=predicate,
            matched=False,
            matched_by="rule",
            evidence=f"unknown predicate: {predicate}",
        )

    text = scene_text(scene).lower()
    structural_value = scene.get(predicate)
    if isinstance(structural_value, bool):
        return ConditionFact(
            predicate=predicate,
            matched=structural_value,
            matched_by="rule",
            evidence=f"scene.{predicate}={str(structural_value).lower()}",
        )

    for keyword in _KEYWORDS.get(predicate, ()):
        if keyword.lower() in text:
            return ConditionFact(
                predicate=predicate,
                matched=True,
                matched_by="rule",
                evidence=f"matched keyword: {keyword}",
            )
    return None


def normalize_llm_facts(
    scene: Dict[str, Any],
    predicates: Iterable[str],
    llm_facts: Iterable[ConditionFact],
    *,
    llm_failed: bool,
    required_predicates: Iterable[str] = (),
) -> list[ConditionFact]:
    """Resolve facts with deterministic rules taking precedence over LLM output."""
    llm_map = {
        fact.predicate: fact
        for fact in llm_facts
        if fact.predicate in KNOWN_PREDICATES and fact.matched_by == "llm"
    }
    required = set(required_predicates)
    facts: list[ConditionFact] = []
    for predicate in dict.fromkeys(str(value or "always") for value in predicates):
        deterministic = deterministic_condition(scene, predicate)
        if deterministic is not None:
            facts.append(deterministic)
            continue
        llm_fact = llm_map.get(predicate)
        if llm_fact is not None:
            facts.append(llm_fact)
            continue
        conservative = llm_failed and predicate in required
        facts.append(
            ConditionFact(
                predicate=predicate,
                matched=conservative,
                matched_by="fallback",
                evidence=(
                    "Planner condition judgment failed; required constraint activated conservatively"
                    if conservative
                    else "Planner did not provide a valid condition judgment"
                ),
            )
        )
    return facts


def structural_auto_match(config: Dict[str, Any], scene: Dict[str, Any]) -> bool:
    """Match module, keyword and scene type. Predicates are finalized by Planner."""
    match = config["match"]
    haystack = scene_text(scene).lower()
    modules = [value.lower() for value in match["modules"]]
    keywords = [value.lower() for value in match["keywords"]]
    scene_type = str(scene.get("scene_type", "general"))
    return (
        (not modules or str(scene.get("module", "")).lower() in modules)
        and (not keywords or any(keyword in haystack for keyword in keywords))
        and (not match["scene_types"] or scene_type in match["scene_types"])
    )
