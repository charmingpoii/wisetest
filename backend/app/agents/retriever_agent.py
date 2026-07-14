"""Retriever Agent: fetch knowledge context for each scene."""

from typing import Dict, Optional

from app.agents.base import BaseAgent
from app.agents.state import TestCaseGenerationState
from app.db.session import SessionLocal
from app.services.testcase_service import _fetch_knowledge_context


class RetrieverAgent(BaseAgent):
    """RAG 检索 Agent。

    根据 ``state.category_ids`` 为每个场景检索相关知识库上下文，
    结果写入 ``state.knowledge[scene_index]``。
    带简单 query 缓存，避免同一场景重复检索。
    """

    name = "retriever"

    def run(self, state: TestCaseGenerationState) -> TestCaseGenerationState:
        state.status = "retrieving"
        state.add_log(self.name, "start")

        if not state.category_ids or not state.scenes:
            state.knowledge = {i: None for i in range(len(state.scenes))}
            state.add_log(self.name, "completed", "no categories or scenes, skipped")
            return state

        # 使用独立 session，避免与主线程 session 冲突
        db = SessionLocal()
        try:
            cache: Dict[str, Optional[str]] = {}
            for i, scene_info in enumerate(state.scenes):
                scene_text = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
                requirement = scene_info.get("requirement", "") if isinstance(scene_info, dict) else ""
                query = f"{scene_text} {requirement}".strip()[:500]

                if query in cache:
                    state.knowledge[i] = cache[query]
                    continue

                # 如果 Planner 认为该场景不需要检索，可跳过以节省成本
                plan = state.plan.get(i)
                if plan and not plan.need_retrieval:
                    cache[query] = None
                    state.knowledge[i] = None
                    continue

                knowledge = _fetch_knowledge_context(
                    db,
                    state.category_ids,
                    query,
                    top_k=8,
                )
                cache[query] = knowledge or None
                state.knowledge[i] = knowledge or None
                state.add_log(
                    self.name,
                    "scene_retrieved",
                    f"scene {i+1} retrieved {len(knowledge) if knowledge else 0} chars",
                    scene_index=i,
                    meta={"knowledge_chars": len(knowledge) if knowledge else 0},
                )
        finally:
            db.close()

        state.add_log(self.name, "completed")
        return state
