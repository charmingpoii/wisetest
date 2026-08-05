import pytest

from app.db.models import TestCaseSkill
from app.services.testcase_execution_config import (
    DEFAULT_RULE_CONFIG,
    effective_scene_skills,
    execution_config_from_content,
    normalize_bindings,
    normalize_rule_config,
    normalize_skill_config,
)


def test_rule_count_policy_and_output_validation():
    config = normalize_rule_config({
        "count_policy": {"mode": "fixed_total", "total": 7},
        "output": {"max_steps": 3, "allowed_priorities": ["high", "medium"]},
    })
    assert config["count_policy"]["total"] == 7
    assert config["output"]["max_steps"] == 3
    assert config["count_policy"]["max_extra_per_scene"] == 2
    assert config["coverage"]["required"] == DEFAULT_RULE_CONFIG["coverage"]["required"]

    with pytest.raises(ValueError, match="requires"):
        normalize_rule_config({"count_policy": {"mode": "fixed_total"}})
    with pytest.raises(ValueError, match="unsupported keys"):
        normalize_rule_config({"arbitrary_code": "run()"})
    with pytest.raises(ValueError, match="max_extra_per_scene"):
        normalize_rule_config({"count_policy": {"max_extra_per_scene": 21}})


def test_frontmatter_and_legacy_markdown_defaults():
    config, body = execution_config_from_content(
        "---\nkind: testcase_rule\nexecution_config:\n  count_policy:\n    mode: one_per_scene\n---\n# Notes",
        "rule",
    )
    assert config["count_policy"]["mode"] == "one_per_scene"
    assert body == "# Notes"

    legacy, body = execution_config_from_content("# Legacy guidance", "skill")
    assert legacy["version"] == 1
    assert body == "# Legacy guidance"


def test_binding_compatibility_and_manual_bounds():
    assert normalize_bindings(None, [3, 4]) == [
        {"skill_id": 3, "scope": "global", "scene_indices": []},
        {"skill_id": 4, "scope": "global", "scene_indices": []},
    ]
    with pytest.raises(ValueError, match="unknown scene"):
        normalize_bindings(
            [{"skill_id": 3, "scope": "manual", "scene_indices": [2]}],
            scene_count=2,
        )


def test_global_auto_manual_merge_is_stable(db_session):
    global_skill = TestCaseSkill(
        name="general", content="# general", category="general", visibility="public",
        execution_config=normalize_skill_config({
            "checks": [{"check_id": "negative_path", "required": True, "apply_when": "always", "params": {"categories": ["invalid_input"]}}],
            "retrieval": {"enabled": True, "top_k": 8, "query_suffixes": ["baseline"]},
        }),
    )
    api_skill = TestCaseSkill(
        name="api", content="# api", category="api", visibility="public",
        execution_config=normalize_skill_config({
            "category": "api",
            "match": {"keywords": ["api"], "scene_types": ["general"]},
            "checks": [
                {"check_id": "negative_path", "required": True, "apply_when": "always", "params": {"categories": ["permission_error"]}},
                {"check_id": "http_contract", "required": True, "apply_when": "always", "params": {}},
            ],
            "retrieval": {"enabled": True, "top_k": 12, "query_suffixes": ["status code"]},
        }),
    )
    db_session.add_all([global_skill, api_skill])
    db_session.commit()
    bindings = normalize_bindings([
        {"skill_id": global_skill.id, "scope": "global", "scene_indices": []},
        {"skill_id": api_skill.id, "scope": "auto", "scene_indices": []},
    ])
    effective, snapshots = effective_scene_skills(
        db_session, bindings, [{"scene": "API creates order", "module": "orders"}, {"scene": "render profile"}]
    )
    assert len(snapshots) == 2
    assert effective[0]["skill_ids"] == [global_skill.id, api_skill.id]
    assert effective[1]["skill_ids"] == [global_skill.id]
    negative = next(c for c in effective[0]["checks"] if c["check_id"] == "negative_path")
    assert negative["params"]["categories"] == ["invalid_input", "permission_error"]
    assert effective[0]["retrieval"]["top_k"] == 12


def test_legacy_specialized_skill_keeps_category_recipe(db_session):
    skill = TestCaseSkill(name="legacy api", content="# api", category="api", visibility="public")
    db_session.add(skill)
    db_session.commit()
    effective, _ = effective_scene_skills(
        db_session,
        [{"skill_id": skill.id, "scope": "global", "scene_indices": []}],
        [{"scene": "create order"}],
    )
    check_ids = {check["check_id"] for check in effective[0]["checks"]}
    assert {"happy_path", "negative_path", "http_contract", "idempotency"}.issubset(check_ids)


def test_auto_predicates_and_priority_are_effective(db_session):
    low = TestCaseSkill(
        name="low", content="# low", category="general", visibility="public",
        execution_config=normalize_skill_config({
            "priority": 10,
            "match": {"scene_types": ["general"], "predicates": ["has_auth_or_roles"]},
            "checks": [{"check_id": "happy_path", "required": True, "apply_when": "always", "params": {}}],
        }),
    )
    high = TestCaseSkill(
        name="high", content="# high", category="general", visibility="public",
        execution_config=normalize_skill_config({
            "priority": 900,
            "checks": [{"check_id": "http_contract", "required": True, "apply_when": "always", "params": {}}],
        }),
    )
    unknown = TestCaseSkill(
        name="unknown", content="# unknown", category="general", visibility="public",
        execution_config=normalize_skill_config({
            "match": {"scene_types": ["general"], "predicates": ["invented_predicate"]},
        }),
    )
    db_session.add_all([low, high, unknown])
    db_session.commit()
    bindings = normalize_bindings([
        {"skill_id": low.id, "scope": "auto", "scene_indices": []},
        {"skill_id": high.id, "scope": "global", "scene_indices": []},
        {"skill_id": unknown.id, "scope": "auto", "scene_indices": []},
    ])
    effective, _ = effective_scene_skills(
        db_session,
        bindings,
        [{"scene": "管理员登录并访问 API", "module": "auth"}],
    )
    assert effective[0]["skill_ids"] == [low.id, high.id]
    assert effective[0]["checks"][0]["check_id"] == "http_contract"
    assert any("unknown predicate" in item for item in effective[0]["diagnostics"])
