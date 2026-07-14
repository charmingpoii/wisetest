"""Agentic orchestrator for test case generation."""

from datetime import datetime
from typing import Any, Dict, List, Optional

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
from app.db.models import TestCaseGenerationRun, TestCaseOutline
from app.db.session import SessionLocal


def generate_test_cases_agentic(
    outline_id: int,
    db: Session,
    *,
    run_id: Optional[int] = None,
    category_ids: Optional[List[int]] = None,
    rule_template_id: Optional[int] = None,
    skill_ids: Optional[List[int]] = None,
    experiment_id: Optional[str] = None,
    generation_version: Optional[str] = None,
    max_review_rounds: int = 2,
    concurrency: int = 5,
    continue_on_scene_error: bool = True,
    enable_planner: bool = True,
    enable_reviewer: bool = True,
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

    try:
        # 1. 解析大纲
        state = ParserAgent().run(state)
        _update_run_progress(state, db)

        # 2. 策略规划
        if state.config.enable_planner:
            state = PlannerAgent().run(state)
        else:
            state.status = "planning"
            # 禁用 planner 时，给每个场景一个默认规划
            from app.agents.state import ScenePlan
            for i in range(len(state.scenes)):
                state.plan[i] = ScenePlan(scene_index=i, target_count=None, need_retrieval=True)
        _update_run_progress(state, db)

        # 3. 知识检索
        state = RetrieverAgent().run(state)
        _update_run_progress(state, db)

        # 4. 生成 + 评审循环
        generator = GeneratorAgent(db=db)
        reviewer = ReviewerAgent()
        for attempt in range(state.config.max_review_rounds + 1):
            state = generator.run(state, attempt=attempt)
            _update_run_progress(state, db)

            if not state.config.enable_reviewer:
                break

            state = reviewer.run(state, attempt=attempt)
            _update_run_progress(state, db)

            if all(r.passed for r in state.reviews.values()):
                state.add_log("orchestrator", "review_passed", f"attempt={attempt}")
                break

            if attempt == state.config.max_review_rounds:
                state.error_message = "部分场景未通过 Reviewer，保留最新结果继续导出"
                state.add_log("orchestrator", "review_max_rounds", state.error_message)

        # 5. 格式化输出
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
        file_path=file_path,
        file_type=file_type,
        supplement=outline.supplement or outline.content or None,
        category_ids=category_ids or outline.category_ids,
        rule_template_id=rule_template_id or outline.rule_template_id,
        skill_ids=skill_ids or outline.skill_ids,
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


def _persist_run(state: TestCaseGenerationState, db: Session) -> None:
    """将当前状态持久化到 test_case_generation_runs 表。"""
    try:
        plan_summary = _safe_plan_summary(state.plan)
        review_summary = _safe_review_summary(state.reviews)
        agent_logs = _safe_agent_logs(state.logs)
    except Exception as e:
        logger.error(f"[PERSIST] outline_id={state.outline_id}, run_id={state.run_id}, failed to serialize summary/logs: {e}")
        plan_summary = None
        review_summary = None
        agent_logs = []

    try:
        if state.run_id is None:
            run = TestCaseGenerationRun(
                outline_id=state.outline_id,
                status=state.status,
                current_agent=_current_agent_from_status(state.status),
                total_scenes=len(state.scenes),
                processed_scenes=_count_processed_scenes(state),
                review_round=_current_review_round(state),
                generated_count=sum(len(cases) for cases in state.cases.values()),
                error_message=state.error_message,
                agent_logs=agent_logs,
                plan_summary=plan_summary,
                review_summary=review_summary,
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            state.run_id = run.id
        else:
            run = db.query(TestCaseGenerationRun).filter(TestCaseGenerationRun.id == state.run_id).first()
            if run:
                run.status = state.status
                run.current_agent = _current_agent_from_status(state.status)
                run.total_scenes = len(state.scenes)
                run.processed_scenes = _count_processed_scenes(state)
                run.review_round = _current_review_round(state)
                run.generated_count = sum(len(cases) for cases in state.cases.values())
                run.error_message = state.error_message
                run.agent_logs = agent_logs
                run.plan_summary = plan_summary
                run.review_summary = review_summary
                run.updated_at = datetime.utcnow()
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
        "failed": None,
    }
    return mapping.get(status)


def _count_processed_scenes(state: TestCaseGenerationState) -> int:
    """统计已完成生成的场景数。"""
    return sum(1 for cases in state.cases.values() if cases)


def _current_review_round(state: TestCaseGenerationState) -> int:
    """从 review 报告中推断当前 review 轮次。"""
    if not state.reviews:
        return 0
    # 简单按是否有 review 记录判断为至少 1 轮
    return 1


def _trim_logs(logs: List[Any], max_entries: int = 500) -> List[Dict[str, Any]]:
    """控制单条运行日志上限，避免 JSON 过大。"""
    data = [log.model_dump(mode="json") if hasattr(log, "model_dump") else log for log in logs]
    if len(data) <= max_entries:
        return data
    return data[-max_entries:]


def get_generation_run(db: Session, run_id: int) -> Optional[TestCaseGenerationRun]:
    """查询单条 Agentic 生成运行记录。"""
    return db.query(TestCaseGenerationRun).filter(TestCaseGenerationRun.id == run_id).first()
