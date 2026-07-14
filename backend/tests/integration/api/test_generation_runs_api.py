import json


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
