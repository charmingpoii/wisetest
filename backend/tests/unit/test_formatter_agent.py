from app.agents.formatter_agent import FormatterAgent
from app.agents.state import ReviewReport, TestCaseGenerationState
from app.db.models import TestCaseOutline


def _case(scene_index: int) -> dict:
    return {
        "title": f"case {scene_index}",
        "scene_index": scene_index,
        "steps": [{"step_no": 1, "action": "execute"}],
        "expected_result": "a concrete observable result",
    }


def test_formatter_completes_when_all_scenes_are_covered_despite_count_mismatch(
    monkeypatch,
    db_session,
):
    outline = TestCaseOutline(title="coverage complete", scenes=[{"scene": "A"}, {"scene": "B"}])
    db_session.add(outline)
    db_session.commit()
    monkeypatch.setattr("app.agents.formatter_agent._build_excel", lambda cases: "/tmp/cases.xlsx")
    state = TestCaseGenerationState(
        outline_id=outline.id,
        scenes=[{"scene": "A"}, {"scene": "B"}],
        cases={0: [_case(0)], 1: [_case(1)]},
        count_diagnostics={"missing_items": [{"scene_index": 0, "target": 2, "actual": 1}]},
    )

    result = FormatterAgent(db=db_session).run(state)

    db_session.refresh(outline)
    assert result.status == "completed"
    assert outline.status == "completed"
    assert result.count_diagnostics["missing_items"]


def test_formatter_marks_partial_failed_only_when_a_scene_has_no_case(monkeypatch, db_session):
    outline = TestCaseOutline(title="coverage incomplete", scenes=[{"scene": "A"}, {"scene": "B"}])
    db_session.add(outline)
    db_session.commit()
    monkeypatch.setattr("app.agents.formatter_agent._build_excel", lambda cases: "/tmp/cases.xlsx")
    state = TestCaseGenerationState(
        outline_id=outline.id,
        scenes=[{"scene": "A"}, {"scene": "B"}],
        cases={0: [_case(0)]},
    )

    result = FormatterAgent(db=db_session).run(state)

    db_session.refresh(outline)
    assert result.status == "partial_failed"
    assert outline.status == "partial_failed"
    assert "测试点未覆盖" in result.error_message


def test_formatter_preserves_reviewer_failure_with_cases_present(monkeypatch, db_session):
    outline = TestCaseOutline(title="review incomplete", scenes=[{"scene": "A"}])
    db_session.add(outline)
    db_session.commit()
    monkeypatch.setattr("app.agents.formatter_agent._build_excel", lambda cases: "/tmp/cases.xlsx")
    state = TestCaseGenerationState(
        outline_id=outline.id,
        scenes=[{"scene": "A"}],
        cases={0: [_case(0)]},
        reviews={0: ReviewReport(
            scene_index=0,
            passed=False,
            missing_required_items=["coverage:negative"],
        )},
        status="partial_failed",
    )

    result = FormatterAgent(db=db_session).run(state)

    assert result.status == "partial_failed"
    assert "必选约束缺少证据" in result.error_message
