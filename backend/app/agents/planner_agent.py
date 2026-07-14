"""Planner Agent: decide generation strategy for each scene."""

import json
from typing import List, Optional

from app.agents.base import BaseAgent
from app.agents.state import ScenePlan, ScenePlanOutput, TestCaseGenerationState
from app.core.logging import LOGGER as logger
from app.services.rag_service import rag_service
from app.services.testcase_service import _distribute_scene_budget, _parse_expected_case_count


class PlannerAgent(BaseAgent):
    """测试策略规划 Agent。

    为每个场景输出 ``ScenePlan``，包括目标用例数、覆盖维度、是否检索、优先级分布。
    先基于规则基线 ``_distribute_scene_budget`` 做初始分配，再调用一次结构化 LLM
    对所有场景做微调；LLM 失败时直接回退到规则基线。
    """

    name = "planner"

    # 可选的覆盖维度
    _COVERAGE_DIMENSIONS = [
        "功能",
        "边界",
        "异常",
        "权限",
        "兼容性",
        "性能",
        "数据一致性",
    ]

    def run(self, state: TestCaseGenerationState) -> TestCaseGenerationState:
        state.status = "planning"
        state.add_log(self.name, "start", f"scenes={len(state.scenes)}")

        if not state.scenes:
            state.add_log(self.name, "completed", "no scenes to plan")
            return state

        expected_total = _parse_expected_case_count(state.supplement)
        rule_budgets = _distribute_scene_budget(expected_total, len(state.scenes))

        plans = self._plan_with_llm(state, rule_budgets)
        if plans is None:
            state.add_log(
                self.name,
                "fallback",
                "LLM planning failed, using rule-based budget",
            )
            plans = self._rule_fallback(rule_budgets)

        for plan in plans:
            state.plan[plan.scene_index] = plan

        state.add_log(
            self.name,
            "completed",
            f"planned for {len(plans)} scene(s)",
            meta={
                "expected_total": expected_total,
                "total_target": sum((p.target_count or 0) for p in plans),
            },
        )
        return state

    def _plan_with_llm(
        self,
        state: TestCaseGenerationState,
        rule_budgets: List[Optional[int]],
    ) -> Optional[List[ScenePlan]]:
        """调用一次结构化 LLM 为所有场景做规划。"""
        try:
            scenes_text = self._build_scenes_text(state.scenes, rule_budgets)
            prompt = f"""你是一位资深测试策略规划专家。请为以下每个测试场景制定最小充分覆盖的生成策略。

{scenes_text}

全局补充要求：
{state.supplement or '无'}

输出要求：
1. 每个场景给出 target_count（目标用例数）、coverage_dimensions（覆盖维度列表）、need_retrieval（是否需要检索知识库）、priority_distribution（优先级分布）、reasoning（简要理由）。
2. 覆盖维度请从 {self._COVERAGE_DIMENSIONS} 中选择，简单场景 1-2 个，复杂场景不超过 4 个。
3. 优先级分布形如 {{"高": 1, "中": 2, "低": 1}}，且各优先级之和应等于 target_count。
4. 简单场景 target_count 建议 1-2，普通场景 2-4，复杂场景最多 5。
5. 若补充要求中指定了总用例数，则所有场景的 target_count 之和应接近该总数。
6. need_retrieval 默认为 true；只有当场景明显是通用功能、无需业务知识时才可为 false。"""

            from langchain.schema import HumanMessage, SystemMessage
            messages = [
                SystemMessage(content="你是测试策略规划专家，擅长为不同测试场景制定最小充分覆盖策略。"),
                HumanMessage(content=prompt),
            ]

            structured_llm = rag_service.get_structured_llm(ScenePlanOutput)
            response = structured_llm.invoke(messages)
            if not response or not response.plans:
                return None

            return self._normalize_plans(response.plans, len(state.scenes))
        except Exception as e:
            logger.warning(f"[PLANNER] LLM planning failed: {e}")
            return None

    def _rule_fallback(self, rule_budgets: List[Optional[int]]) -> List[ScenePlan]:
        """LLM 失败时回退到规则基线。"""
        plans: List[ScenePlan] = []
        for i, budget in enumerate(rule_budgets):
            target = budget if budget is not None else 3
            plans.append(
                ScenePlan(
                    scene_index=i,
                    target_count=target,
                    coverage_dimensions=["功能", "异常"],
                    need_retrieval=True,
                    priority_distribution=self._default_priority_distribution(target),
                    reasoning="基于规则基线的默认规划",
                )
            )
        return plans

    def _normalize_plans(
        self,
        plans: List[ScenePlan],
        scene_count: int,
    ) -> List[ScenePlan]:
        """确保每个场景都有规划，补充缺失项。"""
        plan_map = {p.scene_index: p for p in plans if 0 <= p.scene_index < scene_count}
        result: List[ScenePlan] = []
        for i in range(scene_count):
            if i in plan_map:
                plan = plan_map[i]
                # 校验并修正 priority_distribution
                if not plan.priority_distribution or sum(plan.priority_distribution.values()) != (plan.target_count or 0):
                    plan.priority_distribution = self._default_priority_distribution(plan.target_count or 3)
                # 校验覆盖维度
                valid_dims = [d for d in (plan.coverage_dimensions or []) if d in self._COVERAGE_DIMENSIONS]
                if not valid_dims:
                    valid_dims = ["功能", "异常"]
                plan.coverage_dimensions = valid_dims
                result.append(plan)
            else:
                result.append(
                    ScenePlan(
                        scene_index=i,
                        target_count=3,
                        coverage_dimensions=["功能", "异常"],
                        need_retrieval=True,
                        priority_distribution=self._default_priority_distribution(3),
                        reasoning="默认规则补充",
                    )
                )
        return result

    def _build_scenes_text(
        self,
        scenes: List[dict],
        rule_budgets: List[Optional[int]],
    ) -> str:
        """构造供 LLM 阅读的场景列表文本。"""
        lines = []
        for i, scene_info in enumerate(scenes):
            scene = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
            requirement = scene_info.get("requirement", "") if isinstance(scene_info, dict) else ""
            module = scene_info.get("module", "") if isinstance(scene_info, dict) else ""
            budget = rule_budgets[i] if i < len(rule_budgets) else None
            lines.append(
                f"场景 {i}: {scene}\n"
                f"  - 需求: {requirement or '无'}\n"
                f"  - 模块: {module or '无'}\n"
                f"  - 规则基线目标用例数: {budget if budget is not None else '未限定'}"
            )
        return "\n\n".join(lines)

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
