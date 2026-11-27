"""Agentic orchestrator for test case generation."""

from typing import Any, Dict, List, Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.agents import (
    FormatterAgent,
    GeneratorAgent,
    ParserAgent,
    PlannerAgent,
    RetrieverAgent,
    ReviewerAgent,
    TestCaseGenerationState,
)
from app.core.logging import LOGGER as logger
from app.core.time import utc_now
from app.db.models import TestCaseGenerationRun, TestCaseOutline, TestCaseRuleTemplate
from app.services.testcase_execution_config import (
    DEFAULT_RULE_CONFIG,
    effective_scene_skills,
    normalize_bindings,
    normalize_rule_config,
)
from app.db.session import SessionLocal
from app.services.model_runtime import routed_generation


@routed_generation
def generate_test_cases_agentic(
    outline_id: int,
    db: Session,
    *,
    run_id: Optional[int] = None,
    category_ids: Optional[List[int]] = None,
    rule_template_id: Optional[int] = None,
    skill_ids: Optional[List[int]] = None,
    skill_bindings: Optional[List[Dict[str, Any]]] = None,
    count_override: Optional[Dict[str, Any]] = None,
    experiment_id: Optional[str] = None,
    generation_version: Optional[str] = None,
    max_review_rounds: int = 2,
    concurrency: int = 5,
    continue_on_scene_error: bool = True,
    enable_planner: bool = True,
    enable_reviewer: bool = True,
    cancel_check=None,
) -> TestCaseGenerationState:
    """Agentic 测试用例生成入口。

    编排 ParserAgent -> PlannerAgent -> RetrieverAgent -> GeneratorAgent/ReviewerAgent 循环 -> FormatterAgent。
    所有 Agent 通过 ``TestCaseGenerationState`` 传递信息。
    """
    state = _build_state(
        outline_id=outline_id,
        db=db,
        category_ids=category_ids,
        rule_template_id=rule_template_id,
        skill_ids=skill_ids,
        skill_bindings=skill_bindings,
        count_override=count_override,
        experiment_id=experiment_id,
        generation_version=generation_version,
        max_review_rounds=max_review_rounds,
        concurrency=concurrency,
        continue_on_scene_error=continue_on_scene_error,
        enable_planner=enable_planner,
        enable_reviewer=enable_reviewer,
    )
    state.run_id = run_id
    state.add_log("orchestrator", "start", f"outline_id={outline_id}")
    _persist_run(state, db)

    def cancelled() -> bool:
        if not cancel_check or not cancel_check():
            return False
        if state.status != "cancelled":
            state.status = "cancelled"
            state.error_message = "Cancelled by user"
            state.add_log("orchestrator", "cancelled", state.error_message)
            _persist_run(state, db)
        return True

    try:
        if cancelled():
            return state
        # 1. 解析大纲
        state = ParserAgent().run(state)
        _resolve_execution_config(state, db)
        _update_run_progress(state, db)
        if cancelled():
            return state

        # 2. 策略规划
        if state.config.enable_planner:
            state = PlannerAgent().run(state)
        elif state.use_confirmed_outline or state.effective_rule_config["count_policy"]["mode"] != "adaptive" or state.count_override:
            state = PlannerAgent().run(state, use_llm=False)
        else:
            state.status = "planning"
            # 禁用 planner 时，给每个场景一个默认规划
            from app.agents.state import ScenePlan
            for i in range(len(state.scenes)):
                state.plan[i] = ScenePlan(scene_index=i, target_count=None, need_retrieval=False)
        _update_run_progress(state, db)
        if cancelled():
            return state

        # 3. 知识检索
        state = RetrieverAgent().run(state)
        _update_run_progress(state, db)
        if cancelled():
            return state

        # 4. 生成 + 评审循环
        generator = GeneratorAgent(
            db=db,
            on_scene_completed=lambda current_state: _update_run_progress(current_state, db),
        )
        reviewer = ReviewerAgent()
        for attempt in range(state.config.max_review_rounds + 1):
            state = generator.run(state, attempt=attempt)
            _update_run_progress(state, db)
            if cancelled():
                return state

            if not state.config.enable_reviewer:
                break

            state = reviewer.run(state, attempt=attempt)
            _update_run_progress(state, db)
            if cancelled():
                return state

            if all(r.passed for r in state.reviews.values()):
                state.add_log("orchestrator", "review_passed", f"attempt={attempt}")
                break

            if attempt == state.config.max_review_rounds:
                state.error_message = "部分场景未通过 Reviewer，保留最新结果继续导出"
                state.add_log("orchestrator", "review_max_rounds", state.error_message)
                state.status = "partial_failed"

        # 5. 格式化输出
        if cancelled():
            return state
        state = FormatterAgent(db=db).run(state)
        _persist_run(state, db)

    except Exception as e:
        state.status = "failed"
        state.error_message = str(e)
        state.add_log("orchestrator", "error", str(e))
        logger.error(f"[AGENTIC] outline_id={outline_id}, generation failed: {e}")
        _persist_run(state, db)
        raise

    return state


def _build_state(
    outline_id: int,
    db: Session,
    category_ids: Optional[List[int]],
    rule_template_id: Optional[int],
    skill_ids: Optional[List[int]],
    skill_bindings: Optional[List[Dict[str, Any]]],
    count_override: Optional[Dict[str, Any]],
    experiment_id: Optional[str],
    generation_version: Optional[str],
    max_review_rounds: int,
    concurrency: int,
    continue_on_scene_error: bool,
    enable_planner: bool,
    enable_reviewer: bool,
) -> TestCaseGenerationState:
    """从数据库加载大纲并构建初始状态。"""
    outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == outline_id).first()
    if not outline:
        raise ValueError(f"大纲不存在: {outline_id}")

    file_path = outline.file_path
    file_type = None
    if outline.file_name:
        import os
        _, ext = os.path.splitext(outline.file_name)
        file_type = ext.lower()

    return TestCaseGenerationState(
        outline_id=outline_id,
        use_confirmed_outline=outline.outline_confirmed_at is not None,
        scenes=(outline.scenes or []) if outline.outline_confirmed_at else [],
        source_content=(outline.content or '') if outline.outline_confirmed_at else '',
        file_path=file_path,
        file_type=file_type,
        supplement=outline.supplement or outline.content or None,
        category_ids=category_ids or outline.category_ids,
        rule_template_id=rule_template_id or outline.rule_template_id,
        skill_ids=skill_ids if skill_ids is not None else outline.skill_ids,
        skill_bindings=skill_bindings if skill_bindings is not None else (outline.skill_bindings or []),
        count_override=count_override,
        experiment_id=experiment_id or outline.experiment_id,
        generation_version=generation_version or outline.generation_version,
        config={
            "max_review_rounds": max_review_rounds,
            "concurrency": concurrency,
            "continue_on_scene_error": continue_on_scene_error,
            "enable_planner": enable_planner,
            "enable_reviewer": enable_reviewer,
        },
        status="pending",
    )


def _resolve_execution_config(state: TestCaseGenerationState, db: Session) -> None:
    """Resolve immutable rule and per-scene skill snapshots after parsing."""
    rule = None
    if state.rule_template_id:
        rule = db.query(TestCaseRuleTemplate).filter(TestCaseRuleTemplate.id == state.rule_template_id).first()
    effective_rule = normalize_rule_config(rule.execution_config if rule else DEFAULT_RULE_CONFIG)
    if state.count_override:
        policy = dict(effective_rule["count_policy"])
        policy.update(state.count_override)
        effective_rule = normalize_rule_config({**effective_rule, "count_policy": policy})
    bindings = normalize_bindings(
        state.skill_bindings or None,
        legacy_skill_ids=state.skill_ids,
        scene_count=len(state.scenes),
    )
    scene_configs, skill_snapshots = effective_scene_skills(db, bindings, state.scenes)
    state.skill_bindings = bindings
    state.effective_rule_config = effective_rule
    state.effective_scene_skills = scene_configs
    state.skill_snapshots = skill_snapshots
    state.add_log(
        "orchestrator",
        "config_resolved",
        f"bindings={len(bindings)}, scenes={len(scene_configs)}",
        meta={"rule_version": effective_rule["version"]},
    )


def _persist_run(state: TestCaseGenerationState, db: Session) -> None:
    """将当前状态同步到运行记录和列表所读取的大纲记录。"""
    try:
        plan_summary = _safe_plan_summary(state.plan)
        review_summary = _safe_review_summary(state.reviews)
        agent_logs = _safe_agent_logs(state.logs)
    except Exception as e:
        logger.error(f"[PERSIST] outline_id={state.outline_id}, run_id={state.run_id}, failed to serialize summary/logs: {e}")
        plan_summary = None
        review_summary = None
        agent_logs = []

    total_scenes = len(state.scenes)
    processed_scenes = _count_processed_scenes(state)
    generated_count = _count_generated_cases(state)

    try:
        if state.run_id is None:
            run = TestCaseGenerationRun(
                outline_id=state.outline_id,
                status=state.status,
                current_agent=_current_agent_from_status(state.status),
                total_scenes=total_scenes,
                processed_scenes=processed_scenes,
                review_round=_current_review_round(state),
                generated_count=generated_count,
                error_message=state.error_message,
                agent_logs=agent_logs,
                plan_summary=plan_summary,
                review_summary=review_summary,
                effective_config={"rule": state.effective_rule_config, "bindings": state.skill_bindings},
                scene_skill_snapshots={str(k): v for k, v in state.effective_scene_skills.items()},
                count_diagnostics=state.count_diagnostics,
            )
            db.add(run)
            db.flush()
            state.run_id = run.id
        else:
            run = db.query(TestCaseGenerationRun).filter(TestCaseGenerationRun.id == state.run_id).first()
            if run:
                run.status = state.status
                run.current_agent = _current_agent_from_status(state.status)
                run.total_scenes = total_scenes
                run.processed_scenes = max(run.processed_scenes or 0, processed_scenes)
                run.review_round = _current_review_round(state)
                run.generated_count = generated_count
                run.error_message = state.error_message
                run.agent_logs = agent_logs
                run.plan_summary = plan_summary
                run.review_summary = review_summary
                run.effective_config = {**(run.effective_config or {}), "rule": state.effective_rule_config, "bindings": state.skill_bindings}
                run.scene_skill_snapshots = {str(k): v for k, v in state.effective_scene_skills.items()}
                run.count_diagnostics = state.count_diagnostics
                run.updated_at = utc_now()

        outline = db.query(TestCaseOutline).filter(TestCaseOutline.id == state.outline_id).first()
        previous_outline_processed = (outline.processed_scenes or 0) if outline else 0
        outline_processed = max(previous_outline_processed, processed_scenes)
        outline_values = {
            "total_scenes": total_scenes,
            "processed_scenes": outline_processed,
            "generated_count": generated_count,
        }
        if state.scenes:
            outline_values["scenes"] = state.scenes
        db.execute(
            update(TestCaseOutline)
            .where(TestCaseOutline.id == state.outline_id)
            .values(**outline_values)
        )
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"[PERSIST] outline_id={state.outline_id}, run_id={state.run_id}, status={state.status}, db commit failed: {e}")
        raise


def _safe_plan_summary(plan: Dict[int, Any]) -> Optional[Dict[int, Any]]:
    if not plan:
        return None
    try:
        return {i: p.model_dump(mode="json") for i, p in plan.items()}
    except Exception:
        return {i: {"scene_index": p.scene_index} for i, p in plan.items()}


def _safe_review_summary(reviews: Dict[int, Any]) -> Optional[Dict[int, Any]]:
    if not reviews:
        return None
    try:
        return {i: r.model_dump(mode="json") for i, r in reviews.items()}
    except Exception:
        return {i: {"scene_index": r.scene_index, "passed": r.passed} for i, r in reviews.items()}


def _safe_agent_logs(logs: List[Any]) -> List[Dict[str, Any]]:
    try:
        return _trim_logs(logs)
    except Exception:
        safe_logs = []
        for log in logs[-100:]:
            try:
                safe_logs.append(log.model_dump(mode="json") if hasattr(log, "model_dump") else log)
            except Exception:
                safe_logs.append({"agent": getattr(log, "agent", "unknown"), "event": getattr(log, "event", "unknown")})
        return safe_logs


def _update_run_progress(state: TestCaseGenerationState, db: Session) -> None:
    """轻量更新运行进度（不刷新日志全量写入的频繁调用可由调用方控制）。"""
    _persist_run(state, db)


def _current_agent_from_status(status: str) -> Optional[str]:
    """根据状态推断当前 Agent。"""
    mapping = {
        "pending": None,
        "parsing": "parser",
        "planning": "planner",
        "retrieving": "retriever",
        "generating": "generator",
        "reviewing": "reviewer",
        "formatting": "formatter",
        "completed": None,
        "cancelled": None,
        "failed": None,
        "partial_failed": None,
    }
    return mapping.get(status)


def _count_processed_scenes(state: TestCaseGenerationState) -> int:
    """统计已完成生成的场景数。"""
    if state.processed_scene_indices:
        return len(state.processed_scene_indices)
    return sum(1 for cases in state.cases.values() if cases)


def _count_generated_cases(state: TestCaseGenerationState) -> int:
    """Formatter 去重后以最终结果为准，生成中使用当前暂存结果。"""
    if state.final_cases:
        return len(state.final_cases)
    return sum(len(cases) for cases in state.cases.values())


def _current_review_round(state: TestCaseGenerationState) -> int:
    """从 review 报告中推断当前 review 轮次。"""
    return state.review_round


def _trim_logs(logs: List[Any], max_entries: int = 500) -> List[Dict[str, Any]]:
    """控制单条运行日志上限，避免 JSON 过大。"""
    data = [log.model_dump(mode="json") if hasattr(log, "model_dump") else log for log in logs]
    if len(data) <= max_entries:
        return data
    return data[-max_entries:]


def get_generation_run(db: Session, run_id: int) -> Optional[TestCaseGenerationRun]:
    """查询单条 Agentic 生成运行记录。"""
    return db.query(TestCaseGenerationRun).filter(TestCaseGenerationRun.id == run_id).first()
