import re
import threading
from unittest.mock import MagicMock

import pytest

from app.agents.planner_agent import PlannerAgent
from app.agents.state import RetrievalPlan, ScenePlan, ScenePlanOutput, TestCaseGenerationState
from app.services.testcase_execution_config import normalize_rule_config
from app.services.scene_conditions import ConditionFact, KNOWN_PREDICATES


def _negative_condition_facts():
    return [
        ConditionFact(
            predicate=predicate,
            matched=False,
            matched_by="llm",
            evidence="not applicable in test fixture",
        )
        for predicate in sorted(KNOWN_PREDICATES - {"always"})
    ]


def _make_planner_response(plans):
    """Helper to build a mock structured LLM response."""
    for plan in plans:
        if not plan.condition_facts:
            plan.condition_facts = _negative_condition_facts()
    response = MagicMock()
    response.plans = plans
    return response


def _scene_indices_from_messages(messages):
    return [
        int(value)
        for value in re.findall(
            r"^场景 (\d+):",
            messages[-1].content,
            flags=re.MULTILINE,
        )
    ]


def _response_for_messages(messages, target_count=2):
    return _make_planner_response(
        [
            ScenePlan(scene_index=index, target_count=target_count)
            for index in _scene_indices_from_messages(messages)
        ]
    )


def test_planner_respects_total_budget(mock_rag_service):
    plans = [
        ScenePlan(scene_index=0, target_count=2),
        ScenePlan(scene_index=1, target_count=1),
    ]
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value=_make_planner_response(plans))
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "登录"}, {"scene": "注册"}],
        supplement="共生成 3 条用例",
    )
    state = PlannerAgent().run(state)

    assert len(state.plan) == 2
    assert sum(p.base_count for p in state.plan.values()) == 3
    assert sum(p.target_count for p in state.plan.values()) == 3
    assert all(p.coverage_dimensions for p in state.plan.values())


def test_planner_json_mode_prompt_explicitly_requests_json(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value=_make_planner_response([ScenePlan(scene_index=0, target_count=2)])
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "登录"}])
    )

    messages = structured_llm.invoke.call_args.args[0]
    assert "JSON" in "\n".join(str(message.content) for message in messages)


def test_planner_batches_large_outlines(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(side_effect=_response_for_messages)
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": f"场景 {index}"} for index in range(26)],
        )
    )

    assert structured_llm.invoke.call_count == 3
    assert list(state.plan) == list(range(26))
    assert all(plan.target_count == 2 for plan in state.plan.values())


def test_planner_worker_uses_the_selected_model(monkeypatch):
    from app.services.model_runtime import current_model, model_scope

    models = []

    def select_model(*args, **kwargs):
        models.append(current_model())
        return MagicMock(invoke=_response_for_messages)

    monkeypatch.setattr('app.agents.planner_agent.routed_structured_llm', select_model)
    with model_scope({'model': 'selected-provider-model'}):
        state = PlannerAgent().run(TestCaseGenerationState(outline_id=1, scenes=[{'scene': 'A'}]))

    assert models == ['selected-provider-model']
    assert state.plan[0].target_count == 2


def test_planner_falls_back_only_for_failed_batch(mock_rag_service):
    def invoke(messages):
        scene_indices = _scene_indices_from_messages(messages)
        if 25 in scene_indices:
            raise RuntimeError("upstream timeout")
        return _response_for_messages(messages)

    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(side_effect=invoke)
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": f"场景 {index}"} for index in range(26)],
        )
    )

    assert all(state.plan[index].target_count == 2 for index in range(20))
    assert all(state.plan[index].target_count == 3 for index in range(20, 26))
    assert all(state.plan[index].max_count == 3 for index in range(20, 26))
    fallback_log = next(log for log in state.logs if log.event == "batch_fallback")
    assert fallback_log.meta["scene_start"] == 20
    assert fallback_log.meta["scene_end"] == 25
    assert fallback_log.meta["error_type"] == "RuntimeError"
    completed_log = next(log for log in reversed(state.logs) if log.event == "completed")
    assert completed_log.meta["planning_mode"] == "partial_fallback"
    assert completed_log.meta["fallback_batches"] == 1


def test_planner_reports_missing_scenes_from_partial_response(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value=_make_planner_response(
            [
                ScenePlan(scene_index=0, target_count=2),
                ScenePlan(scene_index=2, target_count=2),
            ]
        )
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": "A"}, {"scene": "B"}, {"scene": "C"}],
        )
    )

    assert state.plan[0].target_count == 2
    assert state.plan[1].target_count == 3
    assert state.plan[1].max_count == 3
    assert state.plan[2].target_count == 2
    fallback_log = next(
        log for log in state.logs if log.event == "batch_partial_fallback"
    )
    assert fallback_log.meta["missing_scene_indices"] == [1]


def test_planner_runs_batches_concurrently(mock_rag_service):
    barrier = threading.Barrier(3)

    def invoke(messages):
        barrier.wait(timeout=2)
        return _response_for_messages(messages)

    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(side_effect=invoke)
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": f"场景 {index}"} for index in range(26)],
        )
    )

    assert structured_llm.invoke.call_count == 3
    assert all(plan.target_count == 2 for plan in state.plan.values())


def test_planner_splits_424_scenes_into_43_batches(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(side_effect=_response_for_messages)
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": f"场景 {index}"} for index in range(424)],
        )
    )

    assert structured_llm.invoke.call_count == 43
    assert list(state.plan) == list(range(424))
    completed_log = next(log for log in reversed(state.logs) if log.event == "completed")
    assert completed_log.meta["planning_mode"] == "llm"


def test_planner_accepts_dict_structured_response(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value={
            "plans": [
                ScenePlan(scene_index=0, target_count=2).model_dump(),
            ]
        }
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "登录"}])
    )

    assert state.plan[0].base_count == 2


def test_planner_retries_empty_structured_response(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        side_effect=[
            {"plans": []},
            {"plans": [ScenePlan(scene_index=0, target_count=2).model_dump()]},
        ]
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "登录"}])
    )

    assert structured_llm.invoke.call_count == 2
    assert state.plan[0].base_count == 2
    assert not any(log.event == "batch_fallback" for log in state.logs)


def test_planner_records_raw_usage_when_structured_response_is_empty(
    monkeypatch,
    mock_rag_service,
):
    raw_response = MagicMock()
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value={"parsed": {"plans": []}, "raw": raw_response})
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)
    recorded = []
    monkeypatch.setattr(
        "app.agents.planner_agent.record_outline_llm_usage",
        lambda *args, **kwargs: recorded.append((args, kwargs)),
    )

    PlannerAgent().run(TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}]))

    assert recorded
    assert all(args[3] is raw_response for args, _ in recorded)


def test_planner_recovers_raw_json_with_scene_id_when_structured_parse_is_empty(
    mock_rag_service,
):
    raw_response = MagicMock()
    raw_response.content = '{"plans": [{"scene_id": 0, "target_count": 2}]}'
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(return_value={"parsed": None, "raw": raw_response})
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    )

    assert state.plan[0].base_count == 2
    assert not any(log.event == "batch_fallback" for log in state.logs)


def test_planner_recovers_raw_json_when_structured_adapter_returns_empty_plans(
    mock_rag_service,
):
    raw_response = MagicMock()
    raw_response.content = '{"plans": [{"scene_index": 0, "target_count": 2}]}'
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value={"parsed": ScenePlanOutput(plans=[]), "raw": raw_response}
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "A"}])
    )

    assert state.plan[0].base_count == 2
    assert not any(log.event == "batch_fallback" for log in state.logs)


def test_planner_accepts_scenario_id_alias(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value={"plans": [{"scenario_id": 0, "target_count": 2}]}
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(outline_id=1, scenes=[{"scene": "登录"}])
    )

    assert state.plan[0].base_count == 2


@pytest.mark.parametrize(
    ("count_policy", "expected_targets", "expected_max"),
    [
        ({"mode": "one_per_scene"}, [1] * 26, [1] * 26),
        ({"mode": "fixed_per_scene", "per_scene": 4}, [4] * 26, [4] * 26),
        ({"mode": "fixed_total", "total": 52}, [2] * 26, [2] * 26),
    ],
)
def test_planner_preserves_rule_counts_across_batches(
    mock_rag_service,
    count_policy,
    expected_targets,
    expected_max,
):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        side_effect=lambda messages: _response_for_messages(messages, target_count=5)
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": f"场景 {index}"} for index in range(26)],
            effective_rule_config={"count_policy": count_policy},
        )
    )

    assert [state.plan[index].target_count for index in range(26)] == expected_targets
    assert [state.plan[index].max_count for index in range(26)] == expected_max


def test_planner_ignores_duplicate_and_out_of_range_scene_plans(mock_rag_service):
    structured_llm = MagicMock()
    structured_llm.invoke = MagicMock(
        return_value=_make_planner_response(
            [
                ScenePlan(scene_index=0, target_count=2, reasoning="first"),
                ScenePlan(scene_index=0, target_count=5, reasoning="duplicate"),
                ScenePlan(scene_index=99, target_count=5),
            ]
        )
    )
    mock_rag_service.get_structured_llm = MagicMock(return_value=structured_llm)

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": "A"}, {"scene": "B"}],
        )
    )

    assert state.plan[0].target_count == 2
    assert state.plan[0].reasoning == "first"
    assert state.plan[1].target_count == 3
    assert state.plan[1].max_count == 3


def test_planner_adaptive_fallback_uses_maximum_not_exact_count(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("LLM error"))

    state = PlannerAgent().run(
        TestCaseGenerationState(
            outline_id=1,
            scenes=[{"scene": "A"}, {"scene": "B"}, {"scene": "C"}],
            effective_rule_config={"count_policy": {"mode": "adaptive"}},
        )
    )

    assert all(plan.target_count == 3 for plan in state.plan.values())
    assert all(plan.max_count == 3 for plan in state.plan.values())
    assert all(not plan.count_enforced for plan in state.plan.values())
    assert state.count_diagnostics["target_total"] == 9
    assert state.count_diagnostics["max_by_scene"] == {"0": 3, "1": 3, "2": 3}


def test_planner_fallback_on_llm_failure(mock_rag_service):
    mock_rag_service.get_structured_llm = MagicMock(side_effect=RuntimeError("LLM error"))

    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "A"}, {"scene": "B"}, {"scene": "C"}],
        supplement="生成 6 条用例",
    )
    state = PlannerAgent().run(state)

    assert len(state.plan) == 3
    assert sum(p.base_count for p in state.plan.values()) == 6
    assert sum(p.target_count for p in state.plan.values()) == 6
    assert all(p.max_count == p.target_count == 2 for p in state.plan.values())
    assert any(log.event == "batch_fallback" for log in state.logs)
    completed_log = next(log for log in reversed(state.logs) if log.event == "completed")
    assert completed_log.meta["planning_mode"] == "partial_fallback"


def test_planner_no_scenes(mock_rag_service):
    state = TestCaseGenerationState(outline_id=1, scenes=[])
    state = PlannerAgent().run(state)
    assert state.plan == {}


def _minimal_rule(max_extra_per_scene=2):
    config = normalize_rule_config({
        "count_policy": {"mode": "fixed_per_scene", "per_scene": 1, "max_extra_per_scene": max_extra_per_scene},
        "methodologies": [
            {"method_id": "boundary_value", "enabled": False, "apply_when": "has_boundary_input", "params": {}},
            {"method_id": "equivalence_partition", "enabled": False, "apply_when": "has_classifiable_input", "params": {}},
            {"method_id": "state_transition", "enabled": False, "apply_when": "has_state_change", "params": {}},
            {"method_id": "minimal_combination", "enabled": False, "apply_when": "has_multiple_independent_factors", "params": {}},
        ],
        "coverage": {
            "required": ["functional"],
            "conditional": [{"dimension_id": "boundary", "apply_when": "has_boundary_input"}],
            "optional": [],
        },
    })
    return config


def test_planner_conservatively_activates_required_condition_on_llm_failure():
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "generic operation"}],
        effective_rule_config=_minimal_rule(max_extra_per_scene=1),
    )
    plan = ScenePlan(scene_index=0, target_count=1)

    PlannerAgent()._finalize_scene_plan(state, plan, 1, llm_failed=True)

    fact = next(item for item in plan.condition_facts if item.predicate == "has_boundary_input")
    assert fact.matched is True
    assert fact.matched_by == "fallback"
    assert plan.target_count == plan.max_count == 1
    assert any("cannot cover" in message for message in plan.diagnostics)
    assert "boundary" in plan.coverage_dimensions


def test_planner_enforces_skill_retrieval_boundary_and_suffixes():
    state = TestCaseGenerationState(
        outline_id=1,
        scenes=[{"scene": "generic operation"}],
        effective_rule_config=_minimal_rule(),
        effective_scene_skills={
            0: {
                "skill_ids": [8],
                "sources": [{
                    "skill_id": 8,
                    "priority": 500,
                    "binding_scope": "global",
                    "match_predicates": [],
                    "checks": [],
                    "retrieval": {"enabled": True, "top_k": 5, "query_suffixes": ["contract"]},
                }],
                "checks": [],
                "retrieval": {"enabled": True, "top_k": 5, "query_suffixes": ["contract"]},
            },
        },
    )
    plan = ScenePlan(
        scene_index=0,
        target_count=1,
        retrieval_plan=RetrievalPlan(enabled=True, top_k=20, query_terms=["planner", "contract"]),
    )

    PlannerAgent()._finalize_scene_plan(state, plan, 1, llm_failed=False)

    assert plan.retrieval_plan.enabled is True
    assert plan.retrieval_plan.top_k == 5
    assert plan.retrieval_plan.query_terms == ["contract", "planner"]

    state.effective_scene_skills[0] = {"skill_ids": [], "sources": [], "checks": [], "retrieval": {"enabled": False}}
    second = ScenePlan(scene_index=0, target_count=1, retrieval_plan=RetrievalPlan(enabled=True, top_k=5))
    PlannerAgent()._finalize_scene_plan(state, second, 1, llm_failed=False)
    assert second.retrieval_plan.enabled is False


def test_scene_plan_accepts_null_optional_retrieval_plan():
    plan = ScenePlanOutput.model_validate({"plans": [{"scene_index": 0, "retrieval_plan": None}]})
    assert plan.plans[0].retrieval_plan == RetrievalPlan()
