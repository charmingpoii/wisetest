from pathlib import Path

from app.db.models import TestCaseRuleTemplate, TestCaseSkill
from app.services.testcase_execution_config import execution_config_from_content
from app.utils.init_data import _init_system_rule_template, _init_system_skills


REPO_ROOT = Path(__file__).resolve().parents[3]
RULE_PATH = REPO_ROOT / ".ai" / "rules" / "ai_test_case_rules.md"
SKILL_PATHS = {
    "general": REPO_ROOT / ".ai" / "skills" / "test-case" / "general.md",
    "api": REPO_ROOT / ".ai" / "skills" / "test-case" / "api.md",
    "ui": REPO_ROOT / ".ai" / "skills" / "test-case" / "ui.md",
    "security": REPO_ROOT / ".ai" / "skills" / "test-case" / "security.md",
}


def test_builtin_rule_template_is_executable():
    config, body = execution_config_from_content(RULE_PATH.read_text(encoding="utf-8"), "rule")
    assert config["version"] == 1
    assert config["count_policy"]["mode"] == "adaptive"
    assert config["output"]["max_steps"] == 5
    assert config["failure_policy"]["exact_count_failure"] == "partial_failed"
    assert "系统默认测试用例生成规则" in body


def test_builtin_skill_templates_are_executable():
    required_specialized = {
        "general": {"happy_path", "negative_path", "edge_cases", "state_flow"},
        "api": {"http_contract", "authentication", "parameter_validation", "idempotency", "response_structure"},
        "ui": {"ui_interaction", "ui_feedback"},
        "security": {"authentication", "access_control"},
    }
    for category, path in SKILL_PATHS.items():
        config, body = execution_config_from_content(path.read_text(encoding="utf-8"), "skill")
        check_ids = {check["check_id"] for check in config["checks"]}
        assert config["version"] == 1
        assert config["category"] == category
        assert required_specialized[category].issubset(check_ids)
        assert config["retrieval"]["enabled"] is True
        assert body.strip().startswith("#")


def test_builtin_initialization_persists_file_configs(db_session, monkeypatch):
    monkeypatch.setattr("app.utils.init_data.settings.TEST_CASE_RULES_PATH", str(RULE_PATH))
    _init_system_rule_template(db_session)
    _init_system_skills(db_session)

    rule = db_session.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.is_builtin == True).one()
    assert rule.config_version == 1
    assert rule.execution_config["count_policy"]["mode"] == "adaptive"

    skills = db_session.query(TestCaseSkill).filter(TestCaseSkill.is_builtin == True).all()
    assert {skill.category for skill in skills} == set(SKILL_PATHS)
    assert all(skill.config_version == 1 and skill.execution_config for skill in skills)

    original_ids = {skill.category: skill.id for skill in skills}
    _init_system_rule_template(db_session)
    _init_system_skills(db_session)
    refreshed = db_session.query(TestCaseSkill).filter(TestCaseSkill.is_builtin == True).all()
    assert {skill.category: skill.id for skill in refreshed} == original_ids
