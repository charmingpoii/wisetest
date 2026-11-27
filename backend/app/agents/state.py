"""Unified state object for the multi-agent test case generation pipeline."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.time import utc_now
from app.services.scene_conditions import ConditionFact


class PlanConstraint(BaseModel):
    """Machine-readable scene constraint consumed by downstream agents."""

    item_type: str  # coverage / methodology / skill
    item_id: str
    required: bool = True
    priority: int = 0
    source_type: str  # rule / skill
    source_id: Optional[str] = None
    apply_when: str = "always"
    params: Dict[str, Any] = Field(default_factory=dict)
    matched: bool = True
    matched_by: str = "rule"
    evidence: str = "always"


class RetrievalPlan(BaseModel):
    """The actual, bounded retrieval request for a scene."""

    enabled: bool = False
    top_k: Optional[int] = None
    query_terms: List[str] = Field(default_factory=list)


class ScenePlan(BaseModel):
    """PlannerAgent 为单个场景制定的生成策略。"""

    scene_index: int
    base_count: Optional[int] = None
    target_count: Optional[int] = None
    max_count: Optional[int] = None
    # Adaptive plans use target_count as a planning hint only. Explicit fixed
    # count policies set this flag so quality review can enforce the number.
    count_enforced: bool = True
    constraints: List[PlanConstraint] = Field(default_factory=list)
    condition_facts: List[ConditionFact] = Field(default_factory=list)
    retrieval_plan: RetrievalPlan = Field(default_factory=RetrievalPlan)
    coverage_dimensions: List[str] = Field(default_factory=list)
    need_retrieval: bool = False
    priority_distribution: Dict[str, int] = Field(default_factory=dict)
    reasoning: Optional[str] = None
    methodology_checks: List[str] = Field(default_factory=list)
    skill_checks: List[str] = Field(default_factory=list)
    diagnostics: List[str] = Field(default_factory=list)

    @field_validator("retrieval_plan", mode="before")
    @classmethod
    def normalize_empty_retrieval_plan(cls, value):
        return {} if value is None else value


class CoverageCheck(BaseModel):
    item_type: str
    item_id: str
    covered: bool
    evidence_case_indices: List[int] = Field(default_factory=list)
    reason: Optional[str] = None


class ReviewIssue(BaseModel):
    """ReviewerAgent 发现的单个问题。"""

    type: str  # duplicate / vague_expected / missing_key_point / empty_steps / hallucination
    severity: str  # high / medium / low
    description: str
    suggestion: str


class RequirementCheck(BaseModel):
    requirement_id: str
    covered: bool
    evidence_case_indices: List[int] = Field(default_factory=list)
    reason: Optional[str] = None


class ReviewReport(BaseModel):
    """ReviewerAgent 对单个场景生成结果的评审报告。"""

    scene_index: int
    requirement_checks: List[RequirementCheck] = Field(default_factory=list)
    passed: bool
    issues: List[ReviewIssue] = Field(default_factory=list)
    suggestions: Optional[str] = None
    methodology_checks: List[CoverageCheck] = Field(default_factory=list)
    coverage_checks: List[CoverageCheck] = Field(default_factory=list)
    skill_checks: List[CoverageCheck] = Field(default_factory=list)
    missing_required_items: List[str] = Field(default_factory=list)
    replace_case_indices: List[int] = Field(default_factory=list)
    additional_count: int = 0


class ScenePlanOutput(BaseModel):
    """PlannerAgent 的结构化输出：所有场景的规划。"""

    plans: List[ScenePlan] = Field(default_factory=list)


class ReviewReportOutput(BaseModel):
    """ReviewerAgent 的结构化输出：所有场景的评审报告。"""

    reports: List[ReviewReport] = Field(default_factory=list)


class AgentLog(BaseModel):
    """Agent 执行轨迹日志条目。"""

    timestamp: datetime
    agent: str
    scene_index: Optional[int] = None
    event: str
    message: str
    meta: Optional[Dict[str, Any]] = None


class GenerationConfig(BaseModel):
    """一次 Agentic 生成的运行配置。"""

    max_review_rounds: int = 2
    concurrency: int = 5
    continue_on_scene_error: bool = True
    enable_planner: bool = True
    enable_reviewer: bool = True


class TestCaseGenerationState(BaseModel):
    """贯穿整个 Agentic 生成流程的统一状态对象。

    所有 Agent 通过读写本对象传递信息，禁止 Agent 之间直接调用。
    """

    # ===== 输入 =====
    outline_id: int
    use_confirmed_outline: bool = False
    file_path: Optional[str] = None
    file_type: Optional[str] = None
    supplement: Optional[str] = None
    category_ids: Optional[List[int]] = None
    rule_template_id: Optional[int] = None
    skill_ids: Optional[List[int]] = None
    skill_bindings: List[Dict[str, Any]] = Field(default_factory=list)
    count_override: Optional[Dict[str, Any]] = None
    experiment_id: Optional[str] = None
    generation_version: Optional[str] = None

    # ===== 运行配置 =====
    config: GenerationConfig = Field(default_factory=GenerationConfig)

    # ===== Agent 中间输出 =====
    scenes: List[Dict[str, Any]] = Field(default_factory=list)
    total_scenes: int = 0
    source_content: str = ""
    requirements: List[Dict[str, Any]] = Field(default_factory=list)
    requirement_diagnostics: List[str] = Field(default_factory=list)
    plan: Dict[int, ScenePlan] = Field(default_factory=dict)
    knowledge: Dict[int, Optional[str]] = Field(default_factory=dict)
    cases: Dict[int, List[Dict[str, Any]]] = Field(default_factory=dict)
    processed_scene_indices: set[int] = Field(default_factory=set)
    reviews: Dict[int, ReviewReport] = Field(default_factory=dict)
    effective_rule_config: Dict[str, Any] = Field(default_factory=dict)
    effective_scene_skills: Dict[int, Dict[str, Any]] = Field(default_factory=dict)
    skill_snapshots: List[Dict[str, Any]] = Field(default_factory=list)
    count_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    review_round: int = 0

    # ===== 最终结果 =====
    final_cases: List[Dict[str, Any]] = Field(default_factory=list)
    excel_path: Optional[str] = None
    status: str = "pending"
    error_message: Optional[str] = None

    # ===== 观测性 =====
    logs: List[AgentLog] = Field(default_factory=list)
    run_id: Optional[int] = None

    def add_log(
        self,
        agent: str,
        event: str,
        message: str = "",
        scene_index: Optional[int] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        """追加一条 Agent 轨迹日志。"""
        self.logs.append(
            AgentLog(
                timestamp=utc_now(),
                agent=agent,
                event=event,
                message=message,
                scene_index=scene_index,
                meta=meta,
            )
        )

    def model_dump_for_db(self) -> Dict[str, Any]:
        """返回可安全写入数据库 JSON 字段的字典（datetime 已序列化）。"""
        return self.model_dump(mode="json")
