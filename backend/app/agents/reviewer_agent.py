"""Reviewer Agent: check generated cases quality and give feedback."""

import json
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
        if llm_reports:
            reports = llm_reports

        for report in reports:
            state.reviews[report.scene_index] = report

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
            if actual > target + 1:
                issues.append(
                    ReviewIssue(
                        type="count_mismatch",
                        severity="low",
                        description=f"用例数超出规划: 实际 {actual}, 目标 {target}",
                        suggestion=f"控制该场景用例数在 {target} 条左右，删除冗余用例。",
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
        try:
            prompt = self._build_review_prompt(state, initial_reports)
            from langchain.schema import HumanMessage, SystemMessage
            messages = [
                SystemMessage(content="你是资深测试用例评审专家，擅长发现重复、模糊、遗漏等问题。"),
                HumanMessage(content=prompt),
            ]

            structured_llm = rag_service.get_structured_llm(ReviewReportOutput)
            response = structured_llm.invoke(messages)
            if not response or not response.reports:
                return None

            return self._merge_reports(initial_reports, response.reports)
        except Exception as e:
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

            cases_text = json.dumps(cases, ensure_ascii=False, indent=2)[:2000]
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

注意:
1. 优先发现规则检查未覆盖的遗漏测试点（与 coverage_dimensions 对比）。
2. 若用例内容与场景描述明显无关，标记为 hallucination。
3. 不要过度挑剔，只保留真实影响用例质量的问题。"""

    def _merge_reports(
        self,
        initial_reports: List[ReviewReport],
        llm_reports: List[ReviewReport],
    ) -> List[ReviewReport]:
        """合并规则检查与 LLM 检查结果。"""
        initial_map = {r.scene_index: r for r in initial_reports}
        llm_map = {r.scene_index: r for r in llm_reports if 0 <= r.scene_index < len(initial_reports)}

        merged: List[ReviewReport] = []
        for idx in sorted(initial_map.keys()):
            initial = initial_map[idx]
            llm = llm_map.get(idx)
            if not llm:
                merged.append(initial)
                continue

            # 合并 issues，去重描述
            seen = set()
            all_issues = []
            for issue in initial.issues + llm.issues:
                key = (issue.type, issue.description)
                if key not in seen:
                    seen.add(key)
                    all_issues.append(issue)

            passed = not any(i.severity == "high" for i in all_issues) and llm.passed
            suggestions = llm.suggestions or initial.suggestions
            merged.append(
                ReviewReport(
                    scene_index=idx,
                    passed=passed,
                    issues=all_issues,
                    suggestions=suggestions,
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
