"""Reviewer Agent: check generated cases quality and give feedback."""

import json
import time
from typing import List, Optional

from app.agents.base import BaseAgent
from app.agents.state import (
    ReviewIssue,
    ReviewReport,
    ReviewReportOutput,
    TestCaseGenerationState,
)
from app.core.logging import LOGGER as logger
from app.services.rag_service import rag_service
from app.services.llm_usage_service import record_outline_llm_usage, unwrap_structured_response


class ReviewerAgent(BaseAgent):
    """质量检查 Agent。

    按场景检查 Generator 输出的用例，输出 ``ReviewReport``。
    发现问题时把修改建议写回 ``state.reviews[scene_index]``，
    供 Generator 在下一轮重试时参考。
    """

    name = "reviewer"

    # 模糊预期结果词
    _VAGUE_WORDS = {"正常", "正确", "成功", "失败", "无异常", "ok", "通过", "符合预期"}

    def run(self, state: TestCaseGenerationState, attempt: int = 0) -> TestCaseGenerationState:
        state.status = "reviewing"
        state.review_round = attempt + 1
        state.add_log(self.name, "start", f"attempt={attempt}")

        if not state.cases:
            state.add_log(self.name, "completed", "no cases to review")
            return state

        # 先做一次轻量规则检查，再调用 LLM 做深度检查
        reports: List[ReviewReport] = []
        for scene_index in sorted(state.cases.keys()):
            scene_cases = state.cases.get(scene_index) or []
            report = self._rule_check(scene_index, scene_cases, state)
            reports.append(report)

        # 调用 LLM 做深度评审
        llm_reports = self._llm_review(state, reports)
        reports = self._merge_reports(reports, llm_reports or [], state)

        for report in reports:
            state.reviews[report.scene_index] = report
        non_review_missing = [
            item
            for item in state.count_diagnostics.get("missing_items", [])
            if item.get("type") != "required_constraint"
        ]
        state.count_diagnostics["missing_items"] = non_review_missing + [
            {
                "scene_index": report.scene_index,
                "type": "required_constraint",
                "item_id": item_id,
            }
            for report in reports
            for item_id in report.missing_required_items
        ]

        passed_count = sum(1 for r in reports if r.passed)
        state.add_log(
            self.name,
            "completed",
            f"attempt={attempt}, passed={passed_count}/{len(reports)}",
            meta={"attempt": attempt, "passed": passed_count, "total": len(reports)},
        )
        return state

    def _rule_check(
        self,
        scene_index: int,
        cases: List[dict],
        state: TestCaseGenerationState,
    ) -> ReviewReport:
        """基于规则的快速检查。"""
        issues: List[ReviewIssue] = []
        seen_titles = set()

        if not cases:
            issues.append(
                ReviewIssue(
                    type="missing_key_point",
                    severity="high",
                    description="该测试点未生成任何有效用例",
                    suggestion="重新生成至少一条与当前测试点直接相关的有效用例。",
                )
            )

        for case in cases:
            title = (case.get("title") or "").strip()
            expected = (case.get("expected_result") or "").strip()
            steps = case.get("steps") or []

            # 重复检查
            if title:
                if title in seen_titles:
                    issues.append(
                        ReviewIssue(
                            type="duplicate",
                            severity="high",
                            description=f"用例标题重复: {title[:40]}",
                            suggestion="删除重复用例，或将其合并为不同测试点。",
                        )
                    )
                seen_titles.add(title)

            # 空步骤检查
            valid_steps = [s for s in steps if isinstance(s, dict) and (s.get("action") or "").strip()]
            if not valid_steps:
                issues.append(
                    ReviewIssue(
                        type="empty_steps",
                        severity="high",
                        description=f"用例步骤为空: {title[:40]}",
                        suggestion="补充明确的操作步骤。",
                    )
                )

            # 模糊预期结果检查
            if not expected or expected.lower().strip("。. ") in self._VAGUE_WORDS:
                issues.append(
                    ReviewIssue(
                        type="vague_expected",
                        severity="medium",
                        description=f"预期结果模糊: {expected[:40]}",
                        suggestion="expected_result 必须精准可判定，避免使用'正常/成功/失败'等模糊词。",
                    )
                )

        # 数量偏差检查
        plan = state.plan.get(scene_index)
        if plan and plan.target_count is not None:
            actual = len(cases)
            target = plan.target_count
            if actual < target:
                issues.append(
                    ReviewIssue(
                        type="count_mismatch",
                        severity="high",
                        description=f"用例数低于规划: 实际 {actual}, 目标 {target}",
                        suggestion=f"至少补充到 {target} 条，并优先覆盖缺失的必测项。",
                    )
                )
            elif plan.max_count is not None and actual > plan.max_count:
                issues.append(
                    ReviewIssue(
                        type="count_mismatch",
                        severity="high",
                        description=f"用例数超出上限: 实际 {actual}, 上限 {plan.max_count}",
                        suggestion=f"删除冗余用例并控制在 {plan.max_count} 条以内。",
                    )
                )

        passed = not any(i.severity == "high" for i in issues)
        suggestions = self._build_suggestions(issues)
        return ReviewReport(
            scene_index=scene_index,
            passed=passed,
            issues=issues,
            suggestions=suggestions,
        )

    def _llm_review(
        self,
        state: TestCaseGenerationState,
        initial_reports: List[ReviewReport],
    ) -> Optional[List[ReviewReport]]:
        """调用一次结构化 LLM 对所有场景做深度评审。"""
        response = None
        usage_response = None
        started = time.perf_counter()
        try:
            prompt = self._build_review_prompt(state, initial_reports)
            from langchain.schema import HumanMessage, SystemMessage
            messages = [
                SystemMessage(content="你是资深测试用例评审专家，擅长发现重复、模糊、遗漏等问题。"),
                HumanMessage(content=prompt),
            ]

            structured_llm = rag_service.get_structured_llm(
                ReviewReportOutput,
                include_raw=True,
            )
            response = structured_llm.invoke(messages)
            response, usage_response = unwrap_structured_response(response)
            if isinstance(response, dict):
                response = ReviewReportOutput.model_validate(response)
            record_outline_llm_usage(
                state.outline_id,
                None,
                "reviewer.structured_json",
                usage_response,
                int((time.perf_counter() - started) * 1000),
            )
            if not response or not response.reports:
                return None

            return response.reports
        except Exception as e:
            record_outline_llm_usage(
                state.outline_id,
                None,
                "reviewer.structured_json",
                usage_response or response,
                int((time.perf_counter() - started) * 1000),
                error=e,
            )
            logger.warning(f"[REVIEWER] LLM review failed: {e}")
            return None

    def _build_review_prompt(
        self,
        state: TestCaseGenerationState,
        initial_reports: List[ReviewReport],
    ) -> str:
        """构造评审 prompt。"""
        sections = []
        for report in initial_reports:
            scene_index = report.scene_index
            scene_info = state.scenes[scene_index] if scene_index < len(state.scenes) else {}
            scene_text = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
            plan = state.plan.get(scene_index)
            cases = state.cases.get(scene_index) or []
            skill_config = state.effective_scene_skills.get(scene_index, {})

            cases_text = json.dumps(cases, ensure_ascii=False, indent=2)
            structured_constraints = json.dumps(
                {
                    "target_count": plan.target_count if plan else None,
                    "max_count": plan.max_count if plan else None,
                    "constraints": [
                        item.model_dump(mode="json")
                        for item in (plan.constraints if plan else [])
                        if item.matched
                    ],
                },
                ensure_ascii=False,
            )
            issues_text = "\n".join(
                f"- [{i.severity}] {i.type}: {i.description}"
                for i in report.issues
            ) or "未发现规则级问题"

            sections.append(
                f"""## 场景 {scene_index}
场景描述: {scene_text}
规划覆盖维度: {plan.coverage_dimensions if plan else ['功能', '异常']}
目标用例数: {plan.target_count if plan else '未限定'}

已生成用例:
{cases_text}

Authoritative structured coverage constraints:
{structured_constraints}

规则检查已发现问题:
{issues_text}
"""
            )

        return f"""请对以下场景的生成用例做质量评审。

{chr(10).join(sections)}

请输出每个场景的评审报告:
- passed: 是否通过（若存在 high 级别问题则为 false）
- issues: 问题列表，type 可选 duplicate / vague_expected / missing_key_point / empty_steps / hallucination，severity 可选 high / medium / low
- suggestions: 给生成器的具体修改指令，200 字以内
- methodology_checks / coverage_checks / skill_checks: 对每个已激活约束返回 item_type、item_id、covered、evidence_case_indices（从 0 开始）和 reason
- missing_required_items: 未覆盖必选项，格式为 item_type:item_id
- replace_case_indices: 建议删除或替换的重复、无关、低价值用例索引
- additional_count: 建议补生成数量

注意:
1. 优先发现规则检查未覆盖的遗漏测试点（与 coverage_dimensions 对比）。
2. 若用例内容与场景描述明显无关，标记为 hallucination。
3. 只能评审当前场景规划中已激活的约束，不得新增约束 ID。
4. covered=true 必须给出至少一个真实用例索引作为证据。
5. 不要过度挑剔，只保留真实影响用例质量的问题。"""

    def _merge_reports(
        self,
        initial_reports: List[ReviewReport],
        llm_reports: List[ReviewReport],
        state: TestCaseGenerationState,
    ) -> List[ReviewReport]:
        """合并规则检查与 LLM 检查结果。"""
        initial_map = {r.scene_index: r for r in initial_reports}
        llm_map = {r.scene_index: r for r in llm_reports if r.scene_index in initial_map}

        merged: List[ReviewReport] = []
        for idx in sorted(initial_map.keys()):
            initial = initial_map[idx]
            llm = llm_map.get(idx)
            if not llm:
                llm = ReviewReport(scene_index=idx, passed=initial.passed)

            # 合并 issues，去重描述
            seen = set()
            all_issues = []
            for issue in initial.issues + llm.issues:
                key = (issue.type, issue.description)
                if key not in seen:
                    seen.add(key)
                    all_issues.append(issue)

            plan = state.plan.get(idx)
            cases = state.cases.get(idx, [])
            active_constraints = {
                (item.item_type, item.item_id): item
                for item in (plan.constraints if plan else [])
                if item.matched
            }
            valid_checks = []
            for check in llm.methodology_checks + llm.coverage_checks + llm.skill_checks:
                key = (check.item_type, check.item_id)
                if key not in active_constraints:
                    continue
                evidence = sorted({value for value in check.evidence_case_indices if 0 <= value < len(cases)})
                valid_checks.append(check.model_copy(update={
                    "covered": bool(check.covered and evidence),
                    "evidence_case_indices": evidence,
                }))
            check_map = {(check.item_type, check.item_id): check for check in valid_checks}
            missing_required = []
            for key, constraint in active_constraints.items():
                check = check_map.get(key)
                if constraint.required and (check is None or not check.covered or not check.evidence_case_indices):
                    missing_required.append(f"{key[0]}:{key[1]}")
            count_missing = bool(plan and plan.target_count is not None and len(cases) < plan.target_count)
            for missing in missing_required:
                all_issues.append(
                    ReviewIssue(
                        type="missing_key_point",
                        severity="high",
                        description=f"required coverage missing: {missing}",
                        suggestion=f"explicitly cover required item {missing}",
                    )
                )
            passed = (
                not any(i.severity == "high" for i in all_issues)
                and llm.passed
                and not missing_required
                and not count_missing
            )
            suggestions = llm.suggestions or initial.suggestions
            valid_replace_indices = sorted({value for value in llm.replace_case_indices if 0 <= value < len(cases)})
            max_count = plan.max_count if plan and plan.max_count is not None else len(cases) + len(missing_required)
            additional_count = max(
                max(0, (plan.target_count if plan and plan.target_count is not None else len(cases)) - (len(cases) - len(valid_replace_indices))),
                min(len(missing_required), max(0, max_count - (len(cases) - len(valid_replace_indices)))),
            )
            merged.append(
                ReviewReport(
                    scene_index=idx,
                    passed=passed,
                    issues=all_issues,
                    suggestions=suggestions,
                    methodology_checks=[check for check in valid_checks if check.item_type == "methodology"],
                    coverage_checks=[check for check in valid_checks if check.item_type == "coverage"],
                    skill_checks=[check for check in valid_checks if check.item_type == "skill"],
                    missing_required_items=missing_required,
                    replace_case_indices=valid_replace_indices,
                    additional_count=additional_count,
                )
            )
        return merged

    def _build_suggestions(self, issues: List[ReviewIssue]) -> Optional[str]:
        """把问题列表聚合为给 Generator 的修改指令。"""
        if not issues:
            return None
        parts = []
        for issue in issues:
            if issue.severity in ("high", "medium"):
                parts.append(f"- {issue.type}: {issue.suggestion}")
        return "\n".join(parts) if parts else None
