"""Planner Agent: decide generation strategy for each scene."""

import concurrent.futures
import json
import time
from contextvars import copy_context
from typing import Dict, List, Optional

from app.agents.base import BaseAgent
from app.agents.state import (
    PlanConstraint,
    RetrievalPlan,
    ScenePlan,
    ScenePlanOutput,
    TestCaseGenerationState,
)
from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.services.rag_service import rag_service
from app.services.model_runtime import structured_llm as routed_structured_llm
from app.services.llm_usage_service import record_outline_llm_usage, unwrap_structured_response
from app.services.testcase_service import _distribute_scene_budget, _parse_expected_case_count
from app.services.scene_conditions import KNOWN_PREDICATES, deterministic_condition, normalize_llm_facts
from app.services.testcase_execution_config import _merge_params, normalize_rule_config


class PlannerAgent(BaseAgent):
    """测试策略规划 Agent。

    为每个场景输出 ``ScenePlan``，包括目标用例数、覆盖维度、是否检索、优先级分布。
    先基于规则基线 ``_distribute_scene_budget`` 做初始分配，再调用一次结构化 LLM
    对所有场景做微调；LLM 失败时直接回退到规则基线。
    """

    name = "planner"
    _BATCH_SIZE = 10
    _BATCH_ATTEMPTS = 3

    # 可选的覆盖维度
    _COVERAGE_DIMENSIONS = [
        "functional", "positive", "negative", "boundary", "permission",
        "state_transition", "compatibility", "performance", "data_consistency",
    ]
    _COVERAGE_ALIASES = {
        "功能": "functional", "正向": "positive", "异常": "negative",
        "边界": "boundary", "权限": "permission", "状态迁移": "state_transition",
        "兼容性": "compatibility", "性能": "performance", "数据一致性": "data_consistency",
    }

    def run(self, state: TestCaseGenerationState, *, use_llm: bool = True) -> TestCaseGenerationState:
        state.status = "planning"
        state.add_log(self.name, "start", f"scenes={len(state.scenes)}")

        if not state.scenes:
            state.add_log(self.name, "completed", "no scenes to plan")
            return state

        rule_budgets = self._rule_budgets(state)

        planning_log_start = len(state.logs)
        plans = self._plan_with_llm(state, rule_budgets) if use_llm else None
        used_full_fallback = plans is None
        if plans is None:
            state.add_log(
                self.name,
                "fallback",
                "LLM planning failed, using rule-based count constraints",
            )
            plans = self._rule_fallback(rule_budgets)

        planning_logs = state.logs[planning_log_start:]
        batch_fallback_logs = [
            log for log in planning_logs if log.event == "batch_fallback"
        ]
        partial_fallback_logs = [
            log for log in planning_logs if log.event == "batch_partial_fallback"
        ]
        fallback_scene_count = sum(
            log.meta["scene_end"] - log.meta["scene_start"] + 1
            for log in batch_fallback_logs
            if log.meta
        ) + sum(
            len(log.meta.get("missing_scene_indices", []))
            for log in partial_fallback_logs
            if log.meta
        )
        if used_full_fallback:
            planning_mode = "rule_fallback"
            fallback_scene_count = len(state.scenes)
        elif batch_fallback_logs or partial_fallback_logs:
            planning_mode = "partial_fallback"
            state.add_log(
                self.name,
                "partial_fallback",
                f"rule fallback applied to {fallback_scene_count} scene(s)",
                meta={
                    "fallback_batches": len(batch_fallback_logs),
                    "fallback_scenes": fallback_scene_count,
                },
            )
        else:
            planning_mode = "llm"

        for plan in plans:
            self._finalize_scene_plan(
                state,
                plan,
                rule_budgets[plan.scene_index],
                llm_failed=(
                    used_full_fallback
                    or "LLM" in (plan.reasoning or "")
                    or not plan.condition_facts
                ),
            )
            state.plan[plan.scene_index] = plan

        state.add_log(
            self.name,
            "completed",
            f"planned for {len(plans)} scene(s)",
            meta={
                "count_mode": state.effective_rule_config.get("count_policy", {}).get("mode", "adaptive"),
                "total_target": sum((p.target_count or 0) for p in plans),
                "total_max": sum((p.max_count or 0) for p in plans),
                "planning_mode": planning_mode,
                "fallback_batches": len(batch_fallback_logs),
                "fallback_scenes": fallback_scene_count,
            },
        )
        state.count_diagnostics = {
            "mode": state.effective_rule_config.get("count_policy", {}).get("mode", "adaptive"),
            "target_total": sum((p.target_count or 0) for p in plans),
            "target_by_scene": {str(p.scene_index): p.target_count for p in plans},
            "max_by_scene": {str(p.scene_index): p.max_count for p in plans},
            "actual_total": 0,
            "filtered_total": 0,
            "missing_items": [],
        }
        return state

    def _rule_budgets(self, state: TestCaseGenerationState) -> List[Optional[int]]:
        policy = state.effective_rule_config.get("count_policy", {"mode": "adaptive"})
        mode, count = policy.get("mode", "adaptive"), len(state.scenes)
        if mode == "one_per_scene":
            return [1] * count
        if mode == "fixed_per_scene":
            return [policy["per_scene"]] * count
        if mode == "fixed_total":
            return _distribute_scene_budget(policy["total"], count)
        if state.use_confirmed_outline or state.count_override:
            return [None] * count
        # Legacy supplement counts remain a supported one-run override.
        legacy_total = _parse_expected_case_count(state.supplement)
        return _distribute_scene_budget(legacy_total, count)

    def _plan_with_llm(
        self,
        state: TestCaseGenerationState,
        rule_budgets: List[Optional[int]],
    ) -> Optional[List[ScenePlan]]:
        """分批调用结构化 LLM 为所有场景做规划。"""
        try:
            plans: List[ScenePlan] = []
            total_batches = (len(state.scenes) + self._BATCH_SIZE - 1) // self._BATCH_SIZE
            batch_specs = [
                (batch_index, start, min(start + self._BATCH_SIZE, len(state.scenes)))
                for batch_index, start in enumerate(
                    range(0, len(state.scenes), self._BATCH_SIZE),
                    start=1,
                )
            ]

            from langchain.schema import HumanMessage, SystemMessage

            def _has_plans(value) -> bool:
                if isinstance(value, dict):
                    return bool(value.get("plans"))
                return bool(getattr(value, "plans", None))

            def _invoke_structured(messages):
                last_error = None
                for _ in range(self._BATCH_ATTEMPTS):
                    response = None
                    usage_response = None
                    started = time.perf_counter()
                    try:
                        structured_response = routed_structured_llm(rag_service,
                            ScenePlanOutput,
                            include_raw=True,
                            bounded_reasoning=True,
                        ).invoke(messages)
                        parse_error = (
                            structured_response.get("parsing_error")
                            if isinstance(structured_response, dict)
                            else None
                        )
                        response, usage_response = unwrap_structured_response(structured_response)
                        if not _has_plans(response):
                            raw_content = getattr(usage_response, "content", None)
                            if isinstance(raw_content, str) and raw_content.strip():
                                raw_content = raw_content.strip()
                                if raw_content.startswith("```"):
                                    raw_content = raw_content.split("\n", 1)[-1]
                                    if raw_content.rstrip().endswith("```"):
                                        raw_content = raw_content.rstrip()[:-3]
                                response = json.loads(raw_content.strip())
                        if isinstance(response, dict):
                            for raw_plan in response.get("plans", []):
                                if (
                                    isinstance(raw_plan, dict)
                                    and "scene_index" not in raw_plan
                                ):
                                    scene_id = raw_plan.get("scenario_id", raw_plan.get("scene_id"))
                                    if scene_id is not None:
                                        raw_plan["scene_index"] = scene_id
                            response = ScenePlanOutput.model_validate(response)
                        if not response or not response.plans:
                            error_detail = f"; parser_error={parse_error}" if parse_error else ""
                            raise ValueError(f"empty structured planning response{error_detail}")
                        record_outline_llm_usage(
                            state.outline_id,
                            None,
                            "planner.structured_json",
                            usage_response,
                            int((time.perf_counter() - started) * 1000),
                        )
                        return response
                    except Exception as exc:
                        record_outline_llm_usage(
                            state.outline_id,
                            None,
                            "planner.structured_json",
                            usage_response or response,
                            int((time.perf_counter() - started) * 1000),
                            error=exc,
                        )
                        last_error = exc
                raise last_error

            def _plan_batch(batch_spec: tuple):
                batch_index, start, end = batch_spec
                scenes_text = self._build_scenes_text(
                    state.scenes[start:end],
                    rule_budgets[start:end],
                    scene_offset=start,
                )
                prompt = f"""你是一位资深测试策略规划专家。请为以下每个测试场景制定最小充分覆盖的生成策略。

{scenes_text}

全局补充要求：
{state.supplement or '无'}

与本批场景相关的原文需求（仅作业务依据）：
{json.dumps([item for item in state.requirements if any(start <= index < end for index in item['scene_indices'])], ensure_ascii=False)}

输出要求：
1. 必须输出合法 JSON 对象，顶层 plans 是数组。每项使用原始场景编号作为 scene_index。不要输出 Markdown 或其他说明文字。
2. 每个场景给出 target_count、coverage_dimensions、retrieval_plan、priority_distribution、reasoning。
3. 覆盖维度请从 {self._COVERAGE_DIMENSIONS} 中选择，简单场景 1-2 个，复杂场景不超过 4 个。
4. 优先级分布形如 {{"高": 1, "中": 2, "低": 1}}，且各优先级之和应等于 target_count。
5. 以可区分的输入或规则结果估算 target_count，不用固定配额。单个输入有双侧闭区间且要求拒绝越界时，预算至少包含两个有效端点和各自相邻的无效值。简单场景建议 1-2，普通场景 2-4，复杂场景最多 5。
6. 若补充要求中指定了总用例数，则所有场景的 target_count 之和应接近该总数。
7. coverage_dimensions 只能使用规范 ID: {self._COVERAGE_DIMENSIONS}。
8. 每个场景必须为以下每个条件都输出一条 condition_facts：{sorted(KNOWN_PREDICATES - {'always'})}。未发现适用证据时，明确返回 matched=false，不要省略。每条结构为 {{"predicate":"has_auth_or_roles","matched":false,"matched_by":"llm","evidence":"原文未规定权限或角色"}}。只有原文或场景确实涉及该条件时才返回 true。普通提交动作不等于业务状态流转，单字段的多个输入值不等于多个独立因素。
9. retrieval_plan 只能在当前场景 Skill 允许检索时启用，top_k 不得超过 Skill 上限，query_terms 可补充但不得删除 Skill 预设词。"""

                messages = [
                    SystemMessage(content="你是测试策略规划专家，擅长为不同测试场景制定最小充分覆盖策略。"),
                    HumanMessage(content=prompt),
                ]

                try:
                    response = _invoke_structured(messages)
                    if isinstance(response, dict):
                        response = ScenePlanOutput.model_validate(response)
                    if not response or not response.plans:
                        raise ValueError("empty structured planning response")
                    expected_indices = set(range(start, end))
                    returned_indices = {
                        plan.scene_index
                        for plan in response.plans
                        if plan.scene_index in expected_indices
                    }
                    missing_indices = sorted(expected_indices - returned_indices)
                    batch_plans = self._normalize_plans(
                        response.plans,
                        range(start, end),
                    )
                    return (
                        batch_index,
                        start,
                        end,
                        batch_plans,
                        missing_indices,
                        None,
                    )
                except Exception as e:
                    batch_plans = self._rule_fallback(
                        rule_budgets[start:end],
                        scene_offset=start,
                        reasoning="LLM 批次规划失败，使用规则基线",
                    )
                    return batch_index, start, end, batch_plans, [], e

            concurrency = max(
                1,
                min(settings.LLM_GENERATION_CONCURRENCY, total_batches),
            )
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
                futures = [executor.submit(copy_context().run, _plan_batch, spec) for spec in batch_specs]
                batch_results = [future.result() for future in futures]

            for batch_index, start, end, batch_plans, missing_indices, error in batch_results:
                plans.extend(batch_plans)
                if error is not None:
                    error_message = str(error)[:500]
                    logger.warning(
                        f"[PLANNER] outline_id={state.outline_id}, "
                        f"batch {batch_index}/{total_batches}, scenes {start}-{end - 1} "
                        f"failed: {type(error).__name__}: {error_message}"
                    )
                    state.add_log(
                        self.name,
                        "batch_fallback",
                        f"batch {batch_index}/{total_batches} used rule-based fallback",
                        meta={
                            "batch": batch_index,
                            "total_batches": total_batches,
                            "scene_start": start,
                            "scene_end": end - 1,
                            "error_type": type(error).__name__,
                            "error": error_message,
                        },
                    )
                    continue

                if missing_indices:
                    state.add_log(
                        self.name,
                        "batch_partial_fallback",
                        f"batch {batch_index}/{total_batches} omitted scenes; rule fallback applied",
                        meta={
                            "batch": batch_index,
                            "total_batches": total_batches,
                            "scene_start": start,
                            "scene_end": end - 1,
                            "missing_scene_indices": missing_indices,
                        },
                    )
                state.add_log(
                    self.name,
                    "batch_completed",
                    f"planned batch {batch_index}/{total_batches}",
                    meta={
                        "batch": batch_index,
                        "total_batches": total_batches,
                        "scene_start": start,
                        "scene_end": end - 1,
                        "planned_count": len(batch_plans),
                    },
                )

            # Structured Rule count policy is authoritative; the LLM cannot change it.
            for plan in plans:
                index = plan.scene_index
                budget = rule_budgets[index]
                if budget is not None:
                    plan.target_count = budget
                    plan.max_count = budget
                    plan.priority_distribution = self._default_priority_distribution(budget)
                elif plan.target_count is not None:
                    plan.max_count = plan.target_count
                elif plan.max_count is None:
                    plan.max_count = 3
                scene_skill = state.effective_scene_skills.get(index, {})
                plan.skill_checks = [c["check_id"] for c in scene_skill.get("checks", []) if c.get("required")]
                plan.methodology_checks = [m["method_id"] for m in state.effective_rule_config.get("methodologies", []) if m.get("enabled")]
                count_budget = plan.target_count if plan.target_count is not None else plan.max_count
                if count_budget and len(plan.skill_checks) > count_budget:
                    plan.diagnostics.append("required checks must be combined within the available count budget")
            return plans
        except Exception as e:
            logger.warning(f"[PLANNER] LLM planning failed: {e}")
            return None

    def _rule_fallback(
        self,
        rule_budgets: List[Optional[int]],
        scene_offset: int = 0,
        reasoning: str = "基于规则基线的默认规划",
    ) -> List[ScenePlan]:
        """LLM 失败时回退到规则基线。"""
        plans: List[ScenePlan] = []
        for i, budget in enumerate(rule_budgets):
            target = budget
            max_count = budget if budget is not None else 3
            plans.append(
                ScenePlan(
                    scene_index=scene_offset + i,
                    target_count=target,
                    max_count=max_count,
                    coverage_dimensions=["functional", "negative"],
                    need_retrieval=False,
                    priority_distribution=(
                        self._default_priority_distribution(target)
                        if target is not None
                        else {}
                    ),
                    reasoning=reasoning,
                )
            )
        return plans

    def _normalize_plans(
        self,
        plans: List[ScenePlan],
        scene_indices: range,
    ) -> List[ScenePlan]:
        """确保每个场景都有规划，补充缺失项。"""
        expected_indices = set(scene_indices)
        plan_map = {}
        for plan in plans:
            if plan.scene_index in expected_indices and plan.scene_index not in plan_map:
                plan_map[plan.scene_index] = plan
        result: List[ScenePlan] = []
        for i in scene_indices:
            if i in plan_map:
                plan = plan_map[i]
                if plan.target_count is not None:
                    plan.max_count = plan.target_count
                elif plan.max_count is None:
                    plan.max_count = 3
                # 校验并修正 priority_distribution
                if not plan.priority_distribution or sum(plan.priority_distribution.values()) != (plan.target_count or 0):
                    plan.priority_distribution = self._default_priority_distribution(plan.target_count or 0)
                # 校验覆盖维度
                valid_dims = [
                    self._COVERAGE_ALIASES.get(d, d)
                    for d in (plan.coverage_dimensions or [])
                    if self._COVERAGE_ALIASES.get(d, d) in self._COVERAGE_DIMENSIONS
                ]
                if not valid_dims:
                    valid_dims = ["functional", "negative"]
                plan.coverage_dimensions = valid_dims
                result.append(plan)
            else:
                result.append(
                    ScenePlan(
                        scene_index=i,
                        target_count=None,
                        max_count=3,
                        coverage_dimensions=["functional", "negative"],
                        need_retrieval=False,
                        priority_distribution={},
                        reasoning="默认规则补充",
                    )
                )
        return result

    def _build_scenes_text(
        self,
        scenes: List[dict],
        rule_budgets: List[Optional[int]],
        scene_offset: int = 0,
    ) -> str:
        """构造供 LLM 阅读的场景列表文本。"""
        lines = []
        for local_index, scene_info in enumerate(scenes):
            scene_index = scene_offset + local_index
            scene = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
            requirement = scene_info.get("requirement", "") if isinstance(scene_info, dict) else ""
            module = scene_info.get("module", "") if isinstance(scene_info, dict) else ""
            budget = rule_budgets[local_index] if local_index < len(rule_budgets) else None
            lines.append(
                f"场景 {scene_index}: {scene}\n"
                f"  - 需求: {requirement or '无'}\n"
                f"  - 模块: {module or '无'}\n"
                f"  - 规则基线目标用例数: {budget if budget is not None else '未限定'}"
            )
        return "\n\n".join(lines)

    def _finalize_scene_plan(
        self,
        state: TestCaseGenerationState,
        plan: ScenePlan,
        rule_budget: Optional[int],
        *,
        llm_failed: bool,
    ) -> None:
        """Make the structured plan authoritative and internally consistent."""
        scene = state.scenes[plan.scene_index]
        scene = scene if isinstance(scene, dict) else {"scene": str(scene)}
        rule = normalize_rule_config(state.effective_rule_config or {})
        state.effective_rule_config = rule
        scene_skill = state.effective_scene_skills.get(plan.scene_index, {})
        proposed_coverage = {
            self._COVERAGE_ALIASES.get(item, item)
            for item in plan.coverage_dimensions
        }

        predicate_items: list[tuple[str, bool]] = []
        for item in rule.get("methodologies", []):
            if item.get("enabled"):
                predicate_items.append((item.get("apply_when", "always"), True))
        for item in rule.get("coverage", {}).get("conditional", []):
            predicate_items.append((item.get("apply_when", "always"), True))
        for source in scene_skill.get("sources", []):
            predicate_items.extend((value, False) for value in source.get("match_predicates", []))
            predicate_items.extend(
                (check.get("apply_when", "always"), bool(check.get("required")))
                for check in source.get("checks", [])
            )
        predicates = [value for value, _ in predicate_items]
        required_predicates = [value for value, required in predicate_items if required]
        supplied_predicates = {fact.predicate for fact in plan.condition_facts if fact.matched_by == "llm"}
        llm_failed = llm_failed or any(
            deterministic_condition(scene, predicate) is None and predicate not in supplied_predicates
            for predicate in required_predicates
        )
        facts = normalize_llm_facts(
            scene,
            predicates,
            plan.condition_facts,
            llm_failed=llm_failed,
            required_predicates=required_predicates,
        )
        fact_map = {fact.predicate: fact for fact in facts}
        plan.condition_facts = facts
        for fact in facts:
            if fact.matched_by == "rule" and fact.evidence.startswith("unknown predicate"):
                plan.diagnostics.append(fact.evidence)
            if fact.matched_by == "fallback":
                plan.diagnostics.append(f"{fact.predicate}: {fact.evidence}")

        active_sources = []
        for source in scene_skill.get("sources", []):
            if source.get("binding_scope") == "auto" and any(
                not fact_map.get(predicate) or not fact_map[predicate].matched
                for predicate in source.get("match_predicates", [])
            ):
                continue
            active_sources.append(source)
        self._rebuild_scene_skills(scene_skill, active_sources, fact_map)
        plan.diagnostics.extend(scene_skill.get("diagnostics", []))

        constraints: list[PlanConstraint] = []
        for item_id in rule.get("coverage", {}).get("required", []):
            constraints.append(self._constraint("coverage", item_id, True, 10000, "rule", None, "always", {}, fact_map))
        for item in rule.get("coverage", {}).get("conditional", []):
            constraints.append(self._constraint("coverage", item["dimension_id"], True, 9000, "rule", None, item.get("apply_when", "always"), {}, fact_map))
        for item_id in rule.get("coverage", {}).get("optional", []):
            constraints.append(PlanConstraint(
                item_type="coverage",
                item_id=item_id,
                required=False,
                priority=100,
                source_type="rule",
                apply_when="planner_selected",
                matched=item_id in proposed_coverage,
                matched_by="llm",
                evidence=("selected by Planner" if item_id in proposed_coverage else "not selected by Planner"),
            ))
        for item in rule.get("methodologies", []):
            if item.get("enabled"):
                constraints.append(self._constraint("methodology", item["method_id"], True, 8000, "rule", None, item.get("apply_when", "always"), item.get("params", {}), fact_map))
        for check in scene_skill.get("checks", []):
            constraints.append(self._constraint(
                "skill", check["check_id"], bool(check.get("required")), int(check.get("priority", 0)),
                "skill", ",".join(str(value) for value in check.get("source_skill_ids", [])),
                check.get("apply_when", "always"), check.get("params", {}), fact_map,
            ))
        plan.constraints = sorted(
            constraints,
            key=lambda item: (not item.required, -item.priority, item.item_type, item.item_id),
        )
        active = [item for item in plan.constraints if item.matched]
        plan.coverage_dimensions = [item.item_id for item in active if item.item_type == "coverage"]
        plan.methodology_checks = [item.item_id for item in active if item.item_type == "methodology"]
        plan.skill_checks = [item.item_id for item in active if item.item_type == "skill"]

        self._apply_count_budget(plan, rule_budget, rule.get("count_policy", {}))
        self._apply_retrieval_plan(plan, scene_skill)

    def _constraint(
        self,
        item_type: str,
        item_id: str,
        required: bool,
        priority: int,
        source_type: str,
        source_id: Optional[str],
        apply_when: str,
        params: Dict,
        facts: Dict,
    ) -> PlanConstraint:
        fact = facts.get(apply_when)
        matched = apply_when == "always" or bool(fact and fact.matched)
        return PlanConstraint(
            item_type=item_type,
            item_id=item_id,
            required=required,
            priority=priority,
            source_type=source_type,
            source_id=source_id,
            apply_when=apply_when,
            params=params,
            matched=matched,
            matched_by=(fact.matched_by if fact else "rule"),
            evidence=(fact.evidence if fact else "apply_when=always"),
        )

    def _rebuild_scene_skills(self, scene_skill: Dict, sources: List[Dict], facts: Dict) -> None:
        checks: Dict[str, Dict] = {}
        retrieval = {"enabled": False, "top_k": 1, "query_suffixes": []}
        active_sorted = sorted(sources, key=lambda item: -item["priority"])
        for source in active_sorted:
            source_retrieval = source.get("retrieval", {})
            if source_retrieval.get("enabled"):
                retrieval["enabled"] = True
                retrieval["top_k"] = max(retrieval["top_k"], int(source_retrieval.get("top_k", 1)))
                retrieval["query_suffixes"] = list(dict.fromkeys(retrieval["query_suffixes"] + source_retrieval.get("query_suffixes", [])))
            for check in source.get("checks", []):
                condition = check.get("apply_when", "always")
                if condition != "always" and (condition not in facts or not facts[condition].matched):
                    continue
                current = checks.get(check["check_id"])
                if current is None:
                    checks[check["check_id"]] = {
                        **check,
                        "source_skill_ids": [source["skill_id"]],
                        "priority": source["priority"],
                    }
                else:
                    current["required"] = current["required"] or check["required"]
                    current["params"] = _merge_params(current.get("params", {}), check.get("params", {}))
                    current["source_skill_ids"].append(source["skill_id"])
                    current["priority"] = max(current["priority"], source["priority"])
        scene_skill["sources"] = active_sorted
        scene_skill["skill_ids"] = [source["skill_id"] for source in active_sorted]
        scene_skill["checks"] = sorted(checks.values(), key=lambda item: -item["priority"])
        scene_skill["retrieval"] = retrieval

    def _apply_count_budget(self, plan: ScenePlan, rule_budget: Optional[int], policy: Dict) -> None:
        mode = policy.get("mode", "adaptive")
        plan.count_enforced = mode != "adaptive" or rule_budget is not None
        base = rule_budget if rule_budget is not None else (plan.target_count or 1)
        extra = int(policy.get("max_extra_per_scene", 2))
        required = [item for item in plan.constraints if item.required and item.matched]
        groups = list(dict.fromkeys(self._constraint_group(item) for item in required))
        minimum = max(1, len(groups))
        max_count = base if plan.count_enforced else base + extra
        target = base if plan.count_enforced else min(max(base, minimum), max_count)
        plan.base_count = base
        plan.target_count = target
        plan.max_count = max_count
        plan.priority_distribution = self._default_priority_distribution(target)
        if target > base:
            plan.diagnostics.append(f"target_count expanded from {base} to {target} for {minimum} required coverage groups")
        if plan.count_enforced and minimum > target:
            plan.diagnostics.append(f"fixed count target={target} cannot cover {minimum} distinct mandatory groups; preserve count and report the gaps")
        elif minimum > max_count:
            accommodated = set(groups[:max_count])
            omitted = [f"{item.item_type}:{item.item_id}" for item in required if self._constraint_group(item) not in accommodated]
            plan.diagnostics.append(f"required constraints exceed max_count={max_count}: {', '.join(dict.fromkeys(omitted))}")

    def _constraint_group(self, item: PlanConstraint) -> str:
        groups = {
            "functional": "positive", "positive": "positive", "happy_path": "positive",
            "http_contract": "positive", "response_structure": "positive", "ui_interaction": "positive",
            "negative": "negative", "negative_path": "negative", "parameter_validation": "negative",
            "authentication": "permission", "access_control": "permission", "permission": "permission",
            "boundary": "boundary", "boundary_value": "boundary", "equivalence_partition": "boundary", "edge_cases": "boundary",
            "state_transition": "state", "state_flow": "state",
        }
        return groups.get(item.item_id, item.item_id)

    def _apply_retrieval_plan(self, plan: ScenePlan, scene_skill: Dict) -> None:
        allowed = scene_skill.get("retrieval", {})
        if not allowed.get("enabled"):
            plan.retrieval_plan = RetrievalPlan(enabled=False)
            plan.need_retrieval = False
            return
        requested = plan.retrieval_plan
        enabled = bool(requested.enabled or plan.need_retrieval)
        if not enabled:
            plan.retrieval_plan = RetrievalPlan(enabled=False)
            plan.need_retrieval = False
            return
        limit = int(allowed.get("top_k", 1))
        top_k = max(1, min(int(requested.top_k or limit), limit))
        terms = list(dict.fromkeys(allowed.get("query_suffixes", []) + requested.query_terms))
        plan.retrieval_plan = RetrievalPlan(enabled=True, top_k=top_k, query_terms=terms)
        plan.need_retrieval = True

    def _default_priority_distribution(self, target_count: int) -> dict:
        """生成默认优先级分布。"""
        if target_count <= 0:
            return {}
        if target_count == 1:
            return {"高": 1}
        if target_count == 2:
            return {"高": 1, "中": 1}
        if target_count == 3:
            return {"高": 1, "中": 1, "低": 1}
        if target_count == 4:
            return {"高": 1, "中": 2, "低": 1}
        return {"高": 1, "中": 3, "低": target_count - 4}
