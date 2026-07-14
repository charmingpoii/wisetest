"""Generator Agent: generate test cases for each scene concurrently."""

import concurrent.futures
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.state import TestCaseGenerationState
from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.services.testcase_service import (
    _generate_test_case_with_retry,
    _load_skills_content,
    _load_test_case_rules,
    _validate_and_clean_cases,
)


class GeneratorAgent(BaseAgent):
    """LLM 生成 Agent。

    并发为每个场景调用现有的单场景生成逻辑，读取 ``state.plan`` 和
    ``state.reviews`` 作为生成指令，结果写入 ``state.cases``。
    """

    name = "generator"

    def __init__(self, db: Optional[Session] = None):
        self.db = db

    def run(self, state: TestCaseGenerationState, attempt: int = 0) -> TestCaseGenerationState:
        state.status = "generating"
        state.add_log(self.name, "start", f"attempt={attempt}, scenes={len(state.scenes)}")

        if not state.scenes:
            state.add_log(self.name, "completed", "no scenes to generate")
            return state

        db = self.db
        if db is None:
            from app.db.session import SessionLocal
            db = SessionLocal()

        try:
            rules_content = _load_test_case_rules(
                template_id=state.rule_template_id,
                db=db,
            )
            skills_content = _load_skills_content(
                skill_ids=state.skill_ids,
                db=db,
            )
        finally:
            if self.db is None:
                db.close()

        supplement = state.supplement or ""
        scene_count = len(state.scenes)

        # 确定本轮需要生成的场景：
        # - 首次生成（attempt=0）：全部场景
        # - 重试轮次（attempt>0）：只生成上一轮未通过评审的场景
        if attempt == 0:
            targets = list(range(scene_count))
        else:
            targets = [
                i for i in range(scene_count)
                if i in state.reviews and not state.reviews[i].passed
            ]
            if not targets:
                state.add_log(self.name, "completed", "no scenes need retry")
                return state

        state.add_log(
            self.name,
            "targets_selected",
            f"attempt={attempt}, target_scenes={len(targets)}",
            meta={"attempt": attempt, "target_scenes": targets},
        )

        results = self._generate_scenes(
            state,
            targets,
            supplement,
            rules_content,
            skills_content,
        )

        for scene_index, case_list in results.items():
            state.cases[scene_index] = case_list

        processed = sum(1 for v in state.cases.values() if v)
        state.add_log(
            self.name,
            "completed",
            f"attempt={attempt}, processed_scenes={processed}/{scene_count}",
            meta={"attempt": attempt, "processed": processed, "total": scene_count},
        )
        return state

    def _generate_scenes(
        self,
        state: TestCaseGenerationState,
        targets: List[int],
        supplement: str,
        rules_content: str,
        skills_content: str,
    ) -> Dict[int, List[dict]]:
        """使用线程池并发生成指定场景的用例，避免 asyncio 事件循环嵌套问题。"""
        concurrency = max(1, settings.LLM_GENERATION_CONCURRENCY)

        def _generate_one(scene_index: int) -> tuple:
            scene_info = state.scenes[scene_index]
            is_dict = isinstance(scene_info, dict)
            scene = scene_info.get("scene", "") if is_dict else str(scene_info)
            requirement = scene_info.get("requirement") if is_dict else None
            module = scene_info.get("module") if is_dict else None
            iteration_version = scene_info.get("iteration_version") if is_dict else None

            plan = state.plan.get(scene_index)
            max_cases = plan.target_count if plan and plan.target_count is not None else None
            extra_instruction = None
            if scene_index in state.reviews:
                extra_instruction = state.reviews[scene_index].suggestions

            knowledge_context = state.knowledge.get(scene_index)

            try:
                logger.info(
                    f"[GENERATOR] outline_id={state.outline_id}, "
                    f"scene {scene_index + 1}/{len(state.scenes)}: {scene[:60]}..."
                )
                case_data_list = _generate_test_case_with_retry(
                    scene,
                    requirement=requirement,
                    iteration_version=iteration_version,
                    module=module,
                    supplement=supplement,
                    knowledge_context=knowledge_context,
                    rules_content=rules_content,
                    skills_content=skills_content,
                    scene_index=scene_index,
                    scene_count=len(state.scenes),
                    max_cases_per_scene=max_cases,
                    max_retries=2,
                    extra_instruction=extra_instruction,
                    outline_id=state.outline_id,
                )
                case_data_list = _validate_and_clean_cases(case_data_list)
                # 归一化 scene_index 和 match_status
                for case in case_data_list:
                    idx = case.get("scene_index", scene_index)
                    try:
                        idx = int(idx)
                    except (TypeError, ValueError):
                        idx = scene_index
                    if not (0 <= idx < len(state.scenes)):
                        idx = scene_index
                    case["scene_index"] = idx
                    score = case.pop("_grounding_score", 1.0)
                    case["match_status"] = "matched" if score >= 0.3 else "unmatched"
                    case["matched_by"] = "ai"
                    case["approval_status"] = "approved"

                return scene_index, case_data_list
            except Exception as e:
                logger.warning(
                    f"[GENERATOR] outline_id={state.outline_id}, "
                    f"scene {scene_index + 1} failed: {e}"
                )
                if not state.config.continue_on_scene_error:
                    raise
                return scene_index, []

        results: Dict[int, List[dict]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = {executor.submit(_generate_one, i): i for i in targets}
            for future in concurrent.futures.as_completed(futures):
                scene_index, case_list = future.result()
                results[scene_index] = case_list

        return results
