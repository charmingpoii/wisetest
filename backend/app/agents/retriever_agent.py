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
            cache: Dict[tuple[str, int], Optional[str]] = {}
            for i, scene_info in enumerate(state.scenes):
                scene_text = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
                requirement = scene_info.get("requirement", "") if isinstance(scene_info, dict) else ""
                plan = state.plan.get(i)
                retrieval = plan.retrieval_plan if plan else None
                if not retrieval or not retrieval.enabled:
                    state.knowledge[i] = None
                    continue
                terms = " ".join(retrieval.query_terms)
                query = f"{scene_text} {requirement} {terms}".strip()[:500]

                cache_key = (query, retrieval.top_k or 1)
                if cache_key in cache:
                    state.knowledge[i] = cache[cache_key]
                    continue

                knowledge = _fetch_knowledge_context(
                    db,
                    state.category_ids,
                    query,
                    top_k=retrieval.top_k or 1,
                )
                cache[cache_key] = knowledge or None
                state.knowledge[i] = knowledge or None
                state.add_log(
                    self.name,
                    "scene_retrieved",
                    f"scene {i+1} retrieved {len(knowledge) if knowledge else 0} chars",
                    scene_index=i,
                    meta={
                        "knowledge_chars": len(knowledge) if knowledge else 0,
                        "top_k": retrieval.top_k,
                        "query_terms": retrieval.query_terms,
                    },
                )
        finally:
            db.close()

        state.add_log(self.name, "completed")
        return state
