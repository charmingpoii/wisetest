"""Formatter Agent: persist test cases to DB and generate Excel."""

from typing import Optional

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.state import TestCaseGenerationState
from app.core.logging import LOGGER as logger
from app.db.models import TestCase, TestCaseOutline
from app.services.testcase_service import (
    _build_excel,
    _deduplicate_cases_global,
    _update_outline,
)


class FormatterAgent(BaseAgent):
    """格式化/输出 Agent。

    对全部生成结果做全局去重，持久化到 ``test_cases`` 表，
    生成 Excel 文件，并更新 ``TestCaseOutline`` 状态。
    """

    name = "formatter"

    def __init__(self, db: Optional[Session] = None):
        self.db = db

    def run(self, state: TestCaseGenerationState) -> TestCaseGenerationState:
        state.status = "formatting"
        state.add_log(self.name, "start")

        # 聚合所有场景的用例
        all_cases: list = []
        for scene_index in sorted(state.cases.keys()):
            scene_cases = state.cases.get(scene_index) or []
            # 确保每条用例携带正确的 scene_index
            for case in scene_cases:
                if isinstance(case, dict):
                    case["scene_index"] = scene_index
            all_cases.extend(scene_cases)

        # 全局去重
        all_cases = _deduplicate_cases_global(all_cases)

        if not all_cases:
            state.status = "failed"
            state.error_message = "去重后无有效用例"
            state.add_log(self.name, "failed", state.error_message)
            return state

        state.final_cases = all_cases
        retained_case_ids = {id(case) for case in all_cases}
        for scene_index, review in state.reviews.items():
            missing_after_dedup = []
            checks = review.coverage_checks + review.methodology_checks + review.skill_checks
            for check in checks:
                if not check.covered:
                    continue
                evidence_retained = any(
                    0 <= case_index < len(state.cases.get(scene_index, []))
                    and id(state.cases[scene_index][case_index]) in retained_case_ids
                    for case_index in check.evidence_case_indices
                )
                if not evidence_retained:
                    missing_after_dedup.append(f"{check.item_type}:{check.item_id}")
            if missing_after_dedup:
                review.passed = False
                review.missing_required_items = list(dict.fromkeys(
                    review.missing_required_items + missing_after_dedup
                ))

        actual_by_scene = {
            scene_index: sum(1 for case in all_cases if case.get("scene_index") == scene_index)
            for scene_index in range(len(state.scenes))
        }
        post_format_count_gaps = [
            {
                "scene_index": scene_index,
                "type": "post_format_count",
                "target": plan.target_count,
                "actual": actual_by_scene.get(scene_index, 0),
            }
            for scene_index, plan in state.plan.items()
            if plan.count_enforced and plan.target_count is not None and actual_by_scene.get(scene_index, 0) < plan.target_count
        ]
        state.count_diagnostics["actual_total"] = len(all_cases)
        state.count_diagnostics["missing_items"] = [
            item for item in state.count_diagnostics.get("missing_items", [])
            if item.get("type") != "post_format_count"
        ] + post_format_count_gaps

        # 持久化到数据库
        from app.services.generation_quality import quality_report
        state.count_diagnostics['quality_report'] = quality_report(state)
        db = self.db
        if db is None:
            from app.db.session import SessionLocal
            db = SessionLocal()

        try:
            self._persist_cases(state, db)
            excel_path = _build_excel(all_cases)
            state.excel_path = excel_path
            covered_scene_indices = {
                case.get("scene_index")
                for case in all_cases
                if isinstance(case, dict) and isinstance(case.get("scene_index"), int)
            }
            missing_scene_indices = [
                scene_index
                for scene_index in range(len(state.scenes))
                if scene_index not in covered_scene_indices
            ]
            failed_reviews = [
                review
                for review in state.reviews.values()
                if not review.passed or review.missing_required_items
            ]
            quality = state.count_diagnostics['quality_report']
            requirement_gaps = quality['requirement_count'] - quality['covered_requirement_count']
            if missing_scene_indices or failed_reviews or post_format_count_gaps or requirement_gaps or state.status == "partial_failed":
                final_status = "partial_failed"
                reasons = []
                if requirement_gaps:
                    reasons.append(f"{requirement_gaps} 个原文需求项缺少通过评审的用例证据")
                if missing_scene_indices:
                    reasons.append(f"{len(missing_scene_indices)} 个测试点未覆盖")
                if failed_reviews:
                    gap_count = sum(len(review.missing_required_items) for review in failed_reviews)
                    reasons.append(f"{len(failed_reviews)} 个场景未通过评审，{gap_count} 个必选约束缺少证据")
                if post_format_count_gaps:
                    reasons.append(f"{len(post_format_count_gaps)} 个场景在去重后低于规划数量")
                if not reasons:
                    reasons.append(state.error_message or "部分必测项未覆盖")
                state.error_message = "；".join(reasons) + "，已保留已生成结果"
            else:
                final_status = "completed"
                state.error_message = None
            _update_outline(
                db,
                state.outline_id,
                result_file_path=excel_path,
                status=final_status,
                generated_count=len(all_cases),
                error_message=state.error_message,
            )
            state.status = final_status
            state.add_log(
                self.name,
                "completed",
                f"persisted {len(all_cases)} case(s), excel={excel_path}",
                meta={
                    "case_count": len(all_cases),
                    "excel_path": excel_path,
                    "failed_review_scenes": len(failed_reviews),
                },
            )
        except Exception as e:
            state.status = "failed"
            state.error_message = f"Excel 导出/持久化失败: {e}"
            state.add_log(self.name, "failed", state.error_message)
            logger.error(f"[FORMATTER] outline_id={state.outline_id}: {e}")
            raise
        finally:
            if self.db is None:
                db.close()

        return state

    def _persist_cases(self, state: TestCaseGenerationState, db: Session) -> None:
        """将最终用例持久化到 test_cases 表。"""
        # 清理旧用例
        deleted = (
            db.query(TestCase)
            .filter(TestCase.outline_id == state.outline_id)
            .delete(synchronize_session=False)
        )
        if deleted:
            logger.info(f"[FORMATTER] cleared {deleted} old test case(s) for outline_id={state.outline_id}")

        for case in state.final_cases:
            score = case.pop("_grounding_score", 1.0)
            tc = TestCase(
                outline_id=state.outline_id,
                requirement=case.get("requirement") or "",
                module=case.get("module") or "",
                title=case.get("title", ""),
                case_type=case.get("case_type", "测试用例"),
                priority=case.get("priority", "中"),
                precondition=case.get("precondition"),
                owner=case.get("owner"),
                steps=case.get("steps", []),
                expected_result=case.get("expected_result"),
                test_data=case.get("test_data"),
                status="草稿",
                scene_index=case.get("scene_index"),
                match_status="matched" if score >= 0.3 else "unmatched",
                matched_by="ai",
                approval_status="pending",
                experiment_id=state.experiment_id,
                generation_version=state.generation_version,
            )
            db.add(tc)
        db.commit()
        logger.info(f"[FORMATTER] persisted {len(state.final_cases)} test case(s) for outline_id={state.outline_id}")
