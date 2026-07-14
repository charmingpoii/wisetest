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

        # 持久化到数据库
        db = self.db
        if db is None:
            from app.db.session import SessionLocal
            db = SessionLocal()

        try:
            self._persist_cases(state, db)
            excel_path = _build_excel(all_cases)
            state.excel_path = excel_path
            _update_outline(
                db,
                state.outline_id,
                result_file_path=excel_path,
                status="completed",
                generated_count=len(all_cases),
                error_message=state.error_message,
            )
            state.status = "completed"
            state.add_log(
                self.name,
                "completed",
                f"persisted {len(all_cases)} case(s), excel={excel_path}",
                meta={"case_count": len(all_cases), "excel_path": excel_path},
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
                approval_status="approved",
                experiment_id=state.experiment_id,
                generation_version=state.generation_version,
            )
            db.add(tc)
        db.commit()
        logger.info(f"[FORMATTER] persisted {len(state.final_cases)} test case(s) for outline_id={state.outline_id}")
