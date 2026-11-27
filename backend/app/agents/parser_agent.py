"""Parser Agent: parse outline file/text into structured scenes."""

from app.agents.base import BaseAgent
from app.agents.state import TestCaseGenerationState
from app.services.testcase_service import parse_outline


class ParserAgent(BaseAgent):
    """大纲解析 Agent。

    调用现有的 ``parse_outline`` 将文件/文字转换为结构化场景列表，
    写入 ``state.scenes``。
    """

    name = "parser"

    def run(self, state: TestCaseGenerationState) -> TestCaseGenerationState:
        state.status = "parsing"
        state.add_log(self.name, "start", f"outline_id={state.outline_id}")

        if state.use_confirmed_outline:
            scenes, content = state.scenes, state.source_content
        else:
            scenes, content = parse_outline(
                state.file_path,
                state.file_type,
                supplement_text=state.supplement,
                outline_id=state.outline_id,
                group_rule_variants=state.config.enable_planner,
            )

        # 统一转换为 dict，方便后续 Agent 使用
        normalized = [s if isinstance(s, dict) else {"scene": str(s)} for s in scenes]
        state.scenes = normalized
        state.source_content = content or state.supplement or ""
        state.total_scenes = len(normalized)
        from app.services.requirement_analysis import analyze_requirements
        from app.services.rag_service import rag_service
        analyze_requirements(state, rag_service)
        state.add_log(
            self.name,
            "completed",
            f"parsed {state.total_scenes} scene(s)",
            meta={"scene_count": state.total_scenes},
        )
        return state
