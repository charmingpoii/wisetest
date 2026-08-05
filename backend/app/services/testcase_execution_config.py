"""Validated, deterministic execution configuration for testcase generation.

Markdown is retained as human and model-facing guidance.  This module owns the
machine-facing configuration so templates cannot inject arbitrary behaviour.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml
from sqlalchemy.orm import Session

from app.db.models import TestCaseRuleTemplate, TestCaseSkill
from app.services.scene_conditions import deterministic_condition, structural_auto_match


RULE_VERSION = 1
SKILL_VERSION = 1
MAX_RETRIEVAL_TOP_K = 20
VALID_COUNT_MODES = {"adaptive", "one_per_scene", "fixed_per_scene", "fixed_total"}
VALID_METHODOLOGIES = {
    "boundary_value", "equivalence_partition", "state_transition", "minimal_combination",
}
VALID_COVERAGE = {
    "functional", "positive", "negative", "boundary", "permission", "state_transition",
    "compatibility", "performance", "data_consistency",
}
VALID_CHECKS = {
    "happy_path", "negative_path", "edge_cases", "state_flow", "http_contract",
    "authentication", "parameter_validation", "idempotency", "response_structure",
    "ui_interaction", "ui_feedback", "access_control",
}
VALID_SCOPES = {"global", "auto", "manual"}
VALID_PRIORITIES = {"high", "medium", "low"}

DEFAULT_RULE_CONFIG: Dict[str, Any] = {
    "version": RULE_VERSION,
    "count_policy": {"mode": "adaptive", "per_scene": None, "total": None, "max_extra_per_scene": 2},
    "methodologies": [
        {"method_id": "boundary_value", "enabled": True, "apply_when": "has_boundary_input", "params": {"max_target_fields": 1, "include_min": True, "include_max": True}},
        {"method_id": "equivalence_partition", "enabled": True, "apply_when": "has_classifiable_input", "params": {"valid_representatives_per_class": 1, "invalid_representatives_per_class": 1}},
        {"method_id": "state_transition", "enabled": True, "apply_when": "has_state_change", "params": {"normal_paths": 1, "illegal_paths": 1}},
        {"method_id": "minimal_combination", "enabled": True, "apply_when": "has_multiple_independent_factors", "params": {"strategy": "pairwise"}},
    ],
    "coverage": {"required": ["functional", "positive", "negative"], "conditional": [{"dimension_id": "boundary", "apply_when": "has_boundary_input"}, {"dimension_id": "permission", "apply_when": "has_auth_or_roles"}, {"dimension_id": "state_transition", "apply_when": "has_state_change"}], "optional": ["compatibility", "performance", "data_consistency"]},
    "output": {"max_steps": 5, "deduplicate": True, "dedup_threshold": 0.72, "required_fields": ["requirement", "module", "title", "case_type", "priority", "precondition", "owner", "steps", "expected_result", "test_data", "scene_index"], "optional_fields": [], "allowed_priorities": ["high", "medium", "low"], "forbid_vague_expected_results": True},
    "model": {"temperature": 0.2},
    "failure_policy": {"max_retries": 2, "exact_count_failure": "partial_failed"},
}

DEFAULT_SKILL_CONFIG: Dict[str, Any] = {
    "version": SKILL_VERSION,
    "category": "general",
    "priority": 100,
    "match": {"modules": [], "keywords": [], "scene_types": ["general"], "predicates": []},
    "checks": [
        {"check_id": "happy_path", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "negative_path", "required": True, "apply_when": "always", "params": {"categories": ["invalid_input", "permission_error", "business_conflict", "duplicate_submission", "network_interruption"]}},
        {"check_id": "edge_cases", "required": True, "apply_when": "has_input_or_resource_limit", "params": {"categories": ["empty", "min_length", "max_length", "zero", "negative", "very_large", "concurrency", "resource_exhaustion"]}},
        {"check_id": "state_flow", "required": True, "apply_when": "has_state_change", "params": {"require_normal_flow": True, "illegal_transitions": 1}},
    ],
    "retrieval": {"enabled": True, "top_k": 8, "query_suffixes": []},
}

SPECIALIZED_CHECKS = {
    "api": [
        {"check_id": "http_contract", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "authentication", "required": True, "apply_when": "has_auth_or_roles", "params": {}},
        {"check_id": "parameter_validation", "required": True, "apply_when": "has_classifiable_input", "params": {}},
        {"check_id": "idempotency", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "response_structure", "required": True, "apply_when": "always", "params": {}},
    ],
    "ui": [
        {"check_id": "ui_interaction", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "ui_feedback", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "edge_cases", "required": True, "apply_when": "has_input_or_resource_limit", "params": {"categories": ["empty", "min_length", "max_length"]}},
    ],
    "security": [
        {"check_id": "authentication", "required": True, "apply_when": "always", "params": {}},
        {"check_id": "access_control", "required": True, "apply_when": "has_auth_or_roles", "params": {}},
        {"check_id": "negative_path", "required": True, "apply_when": "always", "params": {"categories": ["permission_error", "invalid_input"]}},
    ],
}


def default_skill_config(category: str = "general") -> Dict[str, Any]:
    config = copy.deepcopy(DEFAULT_SKILL_CONFIG)
    config["category"] = category or "general"
    if category in SPECIALIZED_CHECKS:
        # Specialized checks enhance the general baseline; they never replace it.
        by_id = {item["check_id"]: item for item in config["checks"]}
        for item in SPECIALIZED_CHECKS[category]:
            if item["check_id"] in by_id:
                by_id[item["check_id"]]["required"] = by_id[item["check_id"]]["required"] or item["required"]
                by_id[item["check_id"]]["params"] = _merge_params(by_id[item["check_id"]].get("params", {}), item.get("params", {}))
            else:
                config["checks"].append(copy.deepcopy(item))
    return config


def split_frontmatter(content: Optional[str]) -> Tuple[Dict[str, Any], str]:
    text = content or ""
    if not text.startswith("---"):
        return {}, text
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, flags=re.DOTALL)
    if not match:
        raise ValueError("YAML frontmatter must be closed with ---")
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML frontmatter: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("YAML frontmatter must be an object")
    return data, text[match.end():]


def _reject_unknown(data: Dict[str, Any], allowed: Iterable[str], label: str) -> None:
    unknown = set(data) - set(allowed)
    if unknown:
        raise ValueError(f"{label} contains unsupported keys: {', '.join(sorted(unknown))}")


def _merge_defaults(defaults: Dict[str, Any], supplied: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(defaults)
    for key, value in supplied.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_defaults(result[key], value)
        else:
            result[key] = value
    return result


def normalize_rule_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    config = config or {}
    _reject_unknown(config, DEFAULT_RULE_CONFIG, "rule_config")
    result = _merge_defaults(DEFAULT_RULE_CONFIG, config)
    if result["version"] != RULE_VERSION:
        raise ValueError("unsupported rule config version")
    policy = result["count_policy"]
    _reject_unknown(policy, {"mode", "per_scene", "total", "max_extra_per_scene"}, "count_policy")
    if policy["mode"] not in VALID_COUNT_MODES:
        raise ValueError("unsupported count_policy.mode")
    for name in ("per_scene", "total"):
        value = policy.get(name)
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 1):
            raise ValueError(f"count_policy.{name} must be a positive integer or null")
    max_extra = policy.get("max_extra_per_scene")
    if not isinstance(max_extra, int) or isinstance(max_extra, bool) or not 0 <= max_extra <= 20:
        raise ValueError("count_policy.max_extra_per_scene must be between 0 and 20")
    if policy["mode"] == "fixed_per_scene" and policy["per_scene"] is None:
        raise ValueError("fixed_per_scene requires count_policy.per_scene")
    if policy["mode"] == "fixed_total" and policy["total"] is None:
        raise ValueError("fixed_total requires count_policy.total")
    for item in result["methodologies"]:
        if not isinstance(item, dict) or item.get("method_id") not in VALID_METHODOLOGIES:
            raise ValueError("unknown methodology")
        _reject_unknown(item, {"method_id", "enabled", "apply_when", "params"}, "methodology")
        if not isinstance(item.get("enabled"), bool) or not isinstance(item.get("params", {}), dict):
            raise ValueError("invalid methodology configuration")
    coverage = result["coverage"]
    if not set(coverage.get("required", []) + coverage.get("optional", [])).issubset(VALID_COVERAGE):
        raise ValueError("unknown coverage dimension")
    for item in coverage.get("conditional", []):
        if not isinstance(item, dict) or item.get("dimension_id") not in VALID_COVERAGE:
            raise ValueError("unknown conditional coverage dimension")
    output = result["output"]
    if not isinstance(output["max_steps"], int) or not 1 <= output["max_steps"] <= 20:
        raise ValueError("output.max_steps must be between 1 and 20")
    if not 0 <= float(output["dedup_threshold"]) <= 1:
        raise ValueError("output.dedup_threshold must be between 0 and 1")
    if not set(output["allowed_priorities"]).issubset(VALID_PRIORITIES):
        raise ValueError("output.allowed_priorities contains an invalid priority")
    return result


def normalize_skill_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    config = config or {}
    _reject_unknown(config, DEFAULT_SKILL_CONFIG, "skill_config")
    result = _merge_defaults(DEFAULT_SKILL_CONFIG, config)
    if result["version"] != SKILL_VERSION:
        raise ValueError("unsupported skill config version")
    if not isinstance(result["priority"], int) or not 0 <= result["priority"] <= 1000:
        raise ValueError("skill priority must be between 0 and 1000")
    match = result["match"]
    for key in ("modules", "keywords", "scene_types", "predicates"):
        if not isinstance(match.get(key), list) or not all(isinstance(v, str) for v in match[key]):
            raise ValueError(f"skill match.{key} must be a list of strings")
    ids = set()
    for check in result["checks"]:
        if not isinstance(check, dict) or check.get("check_id") not in VALID_CHECKS:
            raise ValueError("unknown skill check")
        if check["check_id"] in ids:
            raise ValueError("duplicate skill check_id")
        ids.add(check["check_id"])
        _reject_unknown(check, {"check_id", "required", "apply_when", "params"}, "skill check")
        if not isinstance(check.get("required"), bool) or not isinstance(check.get("params", {}), dict):
            raise ValueError("invalid skill check")
    retrieval = result["retrieval"]
    if not isinstance(retrieval["enabled"], bool) or not isinstance(retrieval["top_k"], int) or not 1 <= retrieval["top_k"] <= MAX_RETRIEVAL_TOP_K:
        raise ValueError(f"retrieval.top_k must be between 1 and {MAX_RETRIEVAL_TOP_K}")
    if not isinstance(retrieval.get("query_suffixes"), list) or not all(isinstance(v, str) for v in retrieval["query_suffixes"]):
        raise ValueError("retrieval.query_suffixes must be a list of strings")
    return result


def execution_config_from_content(content: Optional[str], kind: str) -> Tuple[Dict[str, Any], str]:
    frontmatter, body = split_frontmatter(content)
    key = "rule_config" if kind == "rule" else "skill_config"
    if frontmatter and frontmatter.get("kind") not in {None, f"testcase_{kind}"}:
        raise ValueError(f"frontmatter kind must be testcase_{kind}")
    raw = frontmatter.get("execution_config", frontmatter.get(key, {}))
    if raw is not None and not isinstance(raw, dict):
        raise ValueError("execution_config must be an object")
    return (normalize_rule_config(raw) if kind == "rule" else normalize_skill_config(raw)), body


def normalize_bindings(bindings: Optional[List[Dict[str, Any]]], legacy_skill_ids: Optional[List[int]] = None, scene_count: Optional[int] = None) -> List[Dict[str, Any]]:
    raw = bindings if bindings is not None else [{"skill_id": value, "scope": "global", "scene_indices": []} for value in (legacy_skill_ids or [])]
    if not isinstance(raw, list):
        raise ValueError("skill_bindings must be a list")
    normalized, seen = [], set()
    for binding in raw:
        if not isinstance(binding, dict):
            raise ValueError("each skill binding must be an object")
        _reject_unknown(binding, {"skill_id", "scope", "scene_indices"}, "skill binding")
        skill_id, scope = binding.get("skill_id"), binding.get("scope", "global")
        if isinstance(skill_id, bool) or not isinstance(skill_id, int) or skill_id < 1:
            raise ValueError("skill binding skill_id must be a positive integer")
        if scope not in VALID_SCOPES:
            raise ValueError("skill binding scope must be global, auto, or manual")
        indices = binding.get("scene_indices") or []
        if not isinstance(indices, list) or any(isinstance(i, bool) or not isinstance(i, int) or i < 0 for i in indices):
            raise ValueError("scene_indices must be a list of non-negative integers")
        if scope != "manual" and indices:
            raise ValueError("only manual bindings may include scene_indices")
        if scope == "manual" and not indices:
            raise ValueError("manual binding requires at least one scene index")
        if scene_count is not None and any(i >= scene_count for i in indices):
            raise ValueError("manual binding references an unknown scene")
        key = (skill_id, scope, tuple(sorted(set(indices))))
        if key not in seen:
            seen.add(key)
            normalized.append({"skill_id": skill_id, "scope": scope, "scene_indices": sorted(set(indices))})
    return normalized


def _merge_params(left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(left)
    for key, value in right.items():
        if key not in result:
            result[key] = copy.deepcopy(value)
        elif isinstance(value, list) and isinstance(result[key], list):
            result[key] = list(dict.fromkeys(result[key] + value))
        elif isinstance(value, bool) and isinstance(result[key], bool):
            result[key] = result[key] or value
        elif isinstance(value, int) and isinstance(result[key], int):
            result[key] = max(result[key], value)
        elif result[key] != value:
            raise ValueError(f"incompatible check parameter: {key}")
    return result


def effective_scene_skills(db: Session, bindings: List[Dict[str, Any]], scenes: List[Dict[str, Any]]) -> Tuple[Dict[int, Dict[str, Any]], List[Dict[str, Any]]]:
    skill_ids = sorted({binding["skill_id"] for binding in bindings})
    skills = {skill.id: skill for skill in db.query(TestCaseSkill).filter(TestCaseSkill.id.in_(skill_ids), TestCaseSkill.is_active == True).all()} if skill_ids else {}
    if len(skills) != len(skill_ids):
        raise ValueError("a bound skill does not exist or is inactive")
    configs = {
        skill_id: normalize_skill_config(skill.execution_config or default_skill_config(skill.category))
        for skill_id, skill in skills.items()
    }
    snapshots = [{"skill_id": b["skill_id"], "scope": b["scope"], "scene_indices": b["scene_indices"], "config_version": skills[b["skill_id"]].config_version or SKILL_VERSION, "execution_config": configs[b["skill_id"]]} for b in bindings]
    effective: Dict[int, Dict[str, Any]] = {}
    for index, scene in enumerate(scenes):
        selected = [b for b in bindings if b["scope"] == "global" or (b["scope"] == "manual" and index in b["scene_indices"]) or (b["scope"] == "auto" and structural_auto_match(configs[b["skill_id"]], scene))]
        checks: Dict[str, Dict[str, Any]] = {}
        retrieval = {"enabled": False, "top_k": 1, "query_suffixes": []}
        applied = []
        sources = []
        diagnostics = []
        for binding in selected:
            skill_id, config = binding["skill_id"], configs[binding["skill_id"]]
            predicate_facts = []
            auto_excluded = False
            if binding["scope"] == "auto":
                for predicate in config["match"].get("predicates", []):
                    fact = deterministic_condition(scene, predicate)
                    if fact is not None:
                        predicate_facts.append(fact.model_dump())
                        if not fact.matched:
                            auto_excluded = True
                            diagnostics.append(f"skill {skill_id} auto match rejected: {fact.evidence}")
                            break
            if auto_excluded:
                continue
            applied.append(skill_id)
            sources.append({
                "skill_id": skill_id,
                "priority": config["priority"],
                "binding_scope": binding["scope"],
                "match_predicates": list(config["match"].get("predicates", [])),
                "predicate_facts": predicate_facts,
                "checks": copy.deepcopy(config["checks"]),
                "retrieval": copy.deepcopy(config["retrieval"]),
            })
            retrieval["enabled"] = retrieval["enabled"] or config["retrieval"]["enabled"]
            retrieval["top_k"] = max(retrieval["top_k"], config["retrieval"]["top_k"])
            retrieval["query_suffixes"] = list(dict.fromkeys(retrieval["query_suffixes"] + config["retrieval"]["query_suffixes"]))
            for check in config["checks"]:
                current = checks.get(check["check_id"])
                if current is None:
                    checks[check["check_id"]] = {
                        **copy.deepcopy(check),
                        "source_skill_ids": [skill_id],
                        "priority": config["priority"],
                    }
                else:
                    if current.get("apply_when", "always") != check.get("apply_when", "always"):
                        raise ValueError(f"incompatible check apply_when: {check['check_id']}")
                    current["required"] = current["required"] or check["required"]
                    current["params"] = _merge_params(current.get("params", {}), check.get("params", {}))
                    current["source_skill_ids"].append(skill_id)
                    current["priority"] = max(current["priority"], config["priority"])
        retrieval["top_k"] = min(retrieval["top_k"], MAX_RETRIEVAL_TOP_K)
        ordered_checks = sorted(checks.values(), key=lambda item: -item["priority"])
        effective[index] = {
            "skill_ids": applied,
            "checks": ordered_checks,
            "retrieval": retrieval,
            "sources": sorted(sources, key=lambda item: -item["priority"]),
            "diagnostics": diagnostics,
        }
    return effective, snapshots
