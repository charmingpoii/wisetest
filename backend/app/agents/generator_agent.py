"""Generator Agent: generate test cases for each scene concurrently."""

import concurrent.futures
from contextvars import copy_context
import json
from typing import Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.state import TestCaseGenerationState
from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.services.testcase_service import (
    _generate_test_case_with_retry,
    _load_skills_content,
    _load_test_case_rules,
    _deduplicate_cases,
    _validate_and_clean_cases,
)


class GeneratorAgent(BaseAgent):
    """LLM 生成 Agent。

    并发为每个场景调用现有的单场景生成逻辑，读取 ``state.plan`` 和
    ``state.reviews`` 作为生成指令，结果写入 ``state.cases``。
    """

    name = "generator"

    def __init__(
        self,
        db: Optional[Session] = None,
        on_scene_completed: Optional[Callable[[TestCaseGenerationState], None]] = None,
    ):
        self.db = db
        self.on_scene_completed = on_scene_completed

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
            scene_skills_content = {
                index: _load_skills_content(
                    skill_ids=config.get("skill_ids", []),
                    db=db,
                )
                for index, config in state.effective_scene_skills.items()
            }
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

        self._generate_scenes(
            state,
            targets,
            supplement,
            rules_content,
            scene_skills_content,
            attempt,
        )
        target_set = set(targets)
        state.count_diagnostics["missing_items"] = [
            item
            for item in state.count_diagnostics.get("missing_items", [])
            if item.get("type") != "exact_count" or item.get("scene_index") not in target_set
        ]
        for scene_index in targets:
            plan = state.plan.get(scene_index)
            actual = len(state.cases.get(scene_index, []))
            if plan and plan.count_enforced and plan.target_count is not None and actual < plan.target_count:
                state.count_diagnostics.setdefault("missing_items", []).append({
                    "scene_index": scene_index,
                    "type": "exact_count",
                    "target": plan.target_count,
                    "actual": actual,
                })
        state.count_diagnostics["actual_total"] = sum(len(items) for items in state.cases.values())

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
        scene_skills_content: Dict[int, str],
        attempt: int,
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
            target_count = plan.target_count if plan else None
            previous_cases = list(state.cases.get(scene_index, [])) if scene_index in state.reviews else []
            review = state.reviews.get(scene_index)
            replace_indices = set(review.replace_case_indices if review else [])
            kept_cases = [case for index, case in enumerate(previous_cases) if index not in replace_indices]
            if attempt == 0:
                generation_limit = plan.max_count if plan else None
                if plan and plan.count_enforced and target_count is not None:
                    generation_limit = target_count
            else:
                remaining_capacity = max(0, (plan.max_count if plan and plan.max_count is not None else len(kept_cases) + 3) - len(kept_cases))
                requested = review.additional_count if review else 0
                if requested <= 0 and plan and plan.count_enforced and target_count is not None:
                    requested = max(0, target_count - len(kept_cases))
                generation_limit = min(remaining_capacity, max(1, requested)) if remaining_capacity else 0
            retry_payload = {
                "missing_required_items": review.missing_required_items if review else [],
                "replace_case_indices": sorted(replace_indices),
                "additional_count": generation_limit if attempt else 0,
                "review_suggestions": review.suggestions if review else None,
            }
            if attempt > 0:
                retry_payload["kept_cases"] = [
                    {key: case.get(key) for key in ("title", "test_data", "expected_result")}
                    for case in kept_cases
                ]
                retry_payload["cases_to_replace"] = [
                    {"index": index, "title": case.get("title"), "test_data": case.get("test_data")}
                    for index, case in enumerate(previous_cases)
                    if index in replace_indices
                ]
            extra_instruction = (
                "SOURCE REQUIREMENTS (facts and expected outcomes must be grounded):\n"
                + json.dumps([item for item in state.requirements if scene_index in item['scene_indices']], ensure_ascii=False)
                + "\nDo not assume unspecified UI text, HTTP codes, interface types or persistence side effects. "
                "Apply only the matched constraints in the scene plan. Keep one case per distinct input and expected outcome; do not invent variants to fill a count. "
                "On repair, preserve coverage of existing cases and produce only the missing or replacement cases listed below."
                + "\n"
                "AUTHORITATIVE SCENE PLAN:\n"
                + json.dumps(plan.model_dump(mode="json") if plan else {}, ensure_ascii=False)
                + "\nRETRY INSTRUCTION:\n"
                + json.dumps(retry_payload, ensure_ascii=False)
            )

            knowledge_context = state.knowledge.get(scene_index)
            scene_skill_config = state.effective_scene_skills.get(scene_index, {})
            scene_rules = (
                rules_content
                + "\n\nSTRUCTURED RULE CONSTRAINTS (authoritative):\n"
                + json.dumps(state.effective_rule_config, ensure_ascii=False)
            )
            scene_skills = (
                scene_skills_content.get(scene_index, "")
                + "\n\nSTRUCTURED SKILL CHECKLIST FOR THIS SCENE:\n"
                + json.dumps(scene_skill_config, ensure_ascii=False)
            )

            try:
                logger.info(
                    f"[GENERATOR] outline_id={state.outline_id}, "
                    f"scene {scene_index + 1}/{len(state.scenes)}: {scene[:60]}..."
                )
                if generation_limit == 0:
                    return scene_index, kept_cases
                case_data_list = _generate_test_case_with_retry(
                    scene,
                    requirement=requirement,
                    iteration_version=iteration_version,
                    module=module,
                    supplement=supplement,
                    knowledge_context=knowledge_context,
                    rules_content=scene_rules,
                    skills_content=scene_skills,
                    scene_index=scene_index,
                    scene_count=len(state.scenes),
                    max_cases_per_scene=generation_limit,
                    max_retries=2,
                    extra_instruction=extra_instruction,
                    outline_id=state.outline_id,
                )
                case_data_list = _validate_and_clean_cases(case_data_list)
                if attempt > 0 and not case_data_list:
                    return scene_index, previous_cases
                case_data_list = self._enforce_output_contract(
                    case_data_list,
                    state.effective_rule_config,
                    None if attempt > 0 or not (plan and plan.count_enforced) else target_count,
                    generation_limit,
                    state,
                    scene_index,
                )
                if attempt > 0:
                    case_data_list = _deduplicate_cases(kept_cases + case_data_list)
                    if plan and plan.max_count is not None:
                        case_data_list = case_data_list[:plan.max_count]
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
                    case["approval_status"] = "pending"

                return scene_index, case_data_list
            except Exception as e:
                logger.warning(
                    f"[GENERATOR] outline_id={state.outline_id}, "
                    f"scene {scene_index + 1} failed: {e}"
                )
                if not state.config.continue_on_scene_error:
                    raise
                return scene_index, state.cases.get(scene_index, [])

        results: Dict[int, List[dict]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = {executor.submit(copy_context().run, _generate_one, i): i for i in targets}
            for future in concurrent.futures.as_completed(futures):
                scene_index, case_list = future.result()
                results[scene_index] = case_list
                state.cases[scene_index] = case_list
                state.processed_scene_indices.add(scene_index)
                if self.on_scene_completed:
                    try:
                        self.on_scene_completed(state)
                    except Exception as e:
                        logger.warning(
                            f"[GENERATOR] outline_id={state.outline_id}, "
                            f"failed to persist scene progress: {e}"
                        )

        return results

    def _enforce_output_contract(
        self,
        cases: List[dict],
        rule: Dict,
        target_count: Optional[int],
        max_count: Optional[int],
        state: TestCaseGenerationState,
        scene_index: int,
    ) -> List[dict]:
        output = rule.get("output", {})
        required = output.get("required_fields", [])
        max_steps = output.get("max_steps", 5)
        allowed = set(output.get("allowed_priorities", []))
        priority_aliases = {"高": "high", "中": "medium", "低": "low"}
        accepted: List[dict] = []
        filtered = 0
        for case in cases:
            if any(field not in case for field in required):
                filtered += 1
                continue
            case["steps"] = (case.get("steps") or [])[:max_steps]
            if allowed and priority_aliases.get(str(case.get("priority")), str(case.get("priority")).lower()) not in allowed:
                filtered += 1
                continue
            accepted.append(case)
        if max_count is not None and len(accepted) > max_count:
            filtered += len(accepted) - max_count
            accepted = accepted[:max_count]
        diagnostics = state.count_diagnostics
        diagnostics["filtered_total"] = diagnostics.get("filtered_total", 0) + filtered
        if target_count is not None and len(accepted) < target_count:
            diagnostics.setdefault("missing_items", []).append({
                "scene_index": scene_index,
                "type": "exact_count",
                "target": target_count,
                "actual": len(accepted),
            })
        diagnostics["actual_total"] = diagnostics.get("actual_total", 0) + len(accepted)
        return accepted
