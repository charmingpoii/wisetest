import json
from unittest.mock import patch

from app.db.models import BackgroundJob, TestCase


def _set_llm_for_agentic(mock_rag_service):
    """为 Agentic 流程设置 mock LLM：支持解析场景和生成用例。"""
    def _invoke(messages):
        content = ""
        for m in messages:
            text = getattr(m, "content", "")
            if isinstance(text, str):
                content += text

        if "解析为独立的测试场景" in content or "scenes" in content[-200:]:
            return type("Resp", (), {"content": json.dumps({"scenes": [{"scene": "登录成功", "requirement": "用户登录"}]})})()

        return type("Resp", (), {"content": json.dumps({"cases": [
            {
                "title": "正确密码登录",
                "module": "认证",
                "requirement": "用户登录",
                "priority": "高",
                "steps": [{"step_no": 1, "action": "输入用户名密码"}, {"step_no": 2, "action": "点击登录"}],
                "expected_result": "系统跳转至首页",
                "scene_index": 0,
            }
        ]})})()

    mock_rag_service.llm_gen.invoke.side_effect = _invoke


def test_create_outline_agentic(authorized_client, mock_rag_service):
    _set_llm_for_agentic(mock_rag_service)
    resp = authorized_client.post(
        "/testcases/outlines/create-agentic",
        data={"title": "Agentic 大纲", "supplement": "测试登录功能"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["title"] == "Agentic 大纲"


def test_generate_agentic_and_get_run(authorized_client, mock_rag_service):
    _set_llm_for_agentic(mock_rag_service)

    # 1. 创建大纲
    resp = authorized_client.post(
        "/testcases/outlines/create-agentic",
        data={"title": "Agentic 生成测试", "supplement": "测试登录功能"},
    )
    outline_id = resp.json()["data"]["id"]

    # 2. 触发 Agentic 生成
    resp = authorized_client.post(f"/testcases/outlines/{outline_id}/generate-agentic")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["outline_id"] == outline_id
    assert data["data"]["status"] == "pending"

    # 3. 查询运行记录（可能还未生成 run_id，接口直接返回状态即可）
    # 由于后台任务异步执行，这里只验证接口格式正确


def test_get_generation_run_not_found(authorized_client):
    resp = authorized_client.get("/testcases/generation-runs/999999")
    assert resp.status_code == 404


def test_requirement_outline_requires_confirmation_and_uses_edited_scenes(authorized_client, db_session, monkeypatch):
    from app.core.config import settings
    from app.services.job_service import execute_job
    from app.services import outline_draft_service

    monkeypatch.setattr(settings, "BACKGROUND_JOBS_INLINE", False)
    with patch.object(outline_draft_service, "_fetch_knowledge_context", return_value="参考：登出后会话失效") as retrieval, patch.object(
        outline_draft_service, "_extract_scenes_from_text", return_value=[{"scene": "验证登出", "module": "账户"}]
    ) as draft_llm:
        created = authorized_client.post("/testcases/outlines/create-agentic", data={
            "title": "账户需求", "supplement": "登出后旧会话不可使用", "category_ids": "[17]", "draft_first": "true",
        })
        assert created.status_code == 200, created.text
        row = created.json()["data"]
        path = f"/testcases/outlines/{row['id']}"
        assert row["status"] == "outline_generating"
        assert authorized_client.post(path + "/generate-agentic").status_code == 409
        job = db_session.query(BackgroundJob).filter_by(task_type="testcase.outline_draft").one()
        execute_job(db_session, job)
        assert retrieval.call_args.args[1] == [17]
        assert draft_llm.call_args.kwargs["knowledge_context"] == "参考：登出后会话失效"
    row = authorized_client.get(path).json()["data"]
    assert row["status"] == "outline_draft"
    assert row["scenes"][0]["scene"] == "验证登出"
    assert authorized_client.post(path + "/generate-agentic").status_code == 409
    assert db_session.query(TestCase).filter_by(outline_id=row["id"]).count() == 0
    confirmed = authorized_client.put(path + "/confirm", json={"revision": row["outline_revision"], "scenes": [
        {"module": "账户", "scene": "登出后重新访问已登录页面"}, {"module": "账户", "scene": "重新登录建立新会话"},
    ]})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["outline_confirmed_at"]
    rejected = authorized_client.post(path + "/generate-agentic", data={"count_override": '{"mode":"fixed_total","total":1}'})
    assert rejected.status_code == 400
    started = authorized_client.post(path + "/generate-agentic", data={"count_override": '{"mode":"fixed_total","total":2}'})
    assert started.status_code == 200, started.text
    from app.agents.parser_agent import ParserAgent
    from app.services.agentic_service import _build_state
    state = _build_state(row["id"], db_session, None, None, None, None, None, None, None, 0, 1, True, True, True)
    with patch("app.agents.parser_agent.parse_outline", side_effect=AssertionError("Confirmed scenes must not be replaced")):
        state = ParserAgent().run(state)
    assert state.scenes[0]["scene"] == "登出后重新访问已登录页面"


def test_confirmed_scene_regeneration_uses_persisted_budget(authorized_client, db_session, monkeypatch):
    from app.core.config import settings
    from app.core.time import utc_now
    from app.db.models import TestCaseOutline, TestCaseGenerationRun

    monkeypatch.setattr(settings, "BACKGROUND_JOBS_INLINE", False)
    created = authorized_client.post("/testcases/outlines/create-agentic", data={
        "title": "数量回归", "supplement": "原文中的共99条只是业务描述", "draft_first": "true",
    })
    assert created.status_code == 200, created.text
    outline = db_session.get(TestCaseOutline, created.json()["data"]["id"])
    outline.status = "completed"
    outline.outline_confirmed_at = utc_now()
    outline.scenes = [{"scene": "验证保存"}]
    db_session.add(TestCaseGenerationRun(outline_id=outline.id, status="completed", plan_summary={"0": {"max_count": 2}}))
    db_session.commit()
    cases = [{"title": f"输入{i}", "steps": [{"action": f"输入{i}"}], "expected_result": f"保存{i}"} for i in range(3)]
    with patch("app.api.testcases._generate_test_case_with_retry", return_value=cases) as generate:
        response = authorized_client.post(f"/testcases/outlines/{outline.id}/scenes/0/regenerate")
    assert response.status_code == 200, response.text
    assert generate.call_args.kwargs["max_cases_per_scene"] == 2
    assert response.json()["data"]["count"] == 2
    assert db_session.query(TestCase).filter_by(outline_id=outline.id).count() == 2
