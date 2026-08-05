import json

from sqlalchemy import text

from app.db.models import LLMUsage, TestCase, TestCaseOutline


def _smart_llm_invoke(scenes=None, cases=None):
    """Return a side_effect function for mock llm_gen.invoke.

    The first call(s) are usually scene extraction (parse_outline);
    subsequent calls are test-case generation.
    """
    scenes = scenes or [{"scene": "默认场景", "requirement": None, "module": None, "iteration_version": None}]
    cases = cases or [
        {
            "title": "登录成功测试",
            "module": "认证",
            "requirement": "用户登录",
            "priority": "高",
            "precondition": "用户已注册",
            "steps": [{"step_no": 1, "action": "输入用户名密码"}, {"step_no": 2, "action": "点击登录"}],
            "expected_result": "登录成功，返回 token",
            "test_data": "用户名：admin，密码：admin123",
        }
    ]

    def _invoke(messages):
        content = ""
        for m in messages:
            text = getattr(m, "content", "")
            if isinstance(text, str):
                content += text

        # parse_outline path expects {"scenes": [...]}
        if "测试大纲解析" in content or "解析为独立的测试场景" in content or "scenes" in content[-200:]:
            return type("Resp", (), {"content": json.dumps({"scenes": scenes})})()

        # generate_test_case path expects a list of cases
        return type("Resp", (), {"content": json.dumps(cases)})()

    return _invoke


def _set_llm(mock_rag_service, scenes=None, cases=None):
    mock_rag_service.llm_gen.invoke.side_effect = _smart_llm_invoke(scenes=scenes, cases=cases)


def test_create_outline_text(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "登录成功", "requirement": "用户登录"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={
            "title": "登录模块测试大纲",
            "supplement": "测试用户登录功能，共生成 3 条用例",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["title"] == "登录模块测试大纲"


def test_list_outlines(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "大纲1", "supplement": "场景1"},
    )
    resp = authorized_client.get("/testcases/outlines")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["total"] >= 1


def test_get_outline_detail(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "大纲详情", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["id"] == outline_id


def test_delete_outline_preserves_llm_usage_history(authorized_client, db_session):
    db_session.execute(text("PRAGMA foreign_keys=ON"))
    outline = TestCaseOutline(title="outline with usage", created_by=1)
    db_session.add(outline)
    db_session.commit()
    usage = LLMUsage(
        outline_id=outline.id,
        request_type="generate",
        model="test-model",
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
    )
    db_session.add(usage)
    db_session.commit()
    outline_id = outline.id
    usage_id = usage.id

    response = authorized_client.delete(f"/testcases/outlines/{outline_id}")

    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.query(TestCaseOutline).filter_by(id=outline_id).first() is None
    retained_usage = db_session.query(LLMUsage).filter_by(id=usage_id).one()
    assert retained_usage.outline_id is None


def test_get_outline_scenes(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}, {"scene": "场景2"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "大纲场景", "supplement": "场景1\n场景2"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/scenes")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert isinstance(data["data"], list)


def test_get_outline_scenes_includes_case_stats(authorized_client, db_session):
    outline = TestCaseOutline(
        title="带汇总的场景",
        scenes=[{"scene": "场景1"}, {"scene": "场景2"}],
    )
    db_session.add(outline)
    db_session.flush()
    db_session.add_all([
        TestCase(outline_id=outline.id, title="用例1", scene_index=0, approval_status="approved"),
        TestCase(outline_id=outline.id, title="用例2", scene_index=0, approval_status="rejected"),
    ])
    db_session.commit()

    response = authorized_client.get(f"/testcases/outlines/{outline.id}/scenes")

    assert response.status_code == 200
    scenes = response.json()["data"]
    assert scenes[0]["case_count"] == 2
    assert scenes[0]["approved_count"] == 1
    assert scenes[0]["rejected_count"] == 1
    assert scenes[1]["case_count"] == 0


def test_get_outline_test_cases(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "大纲用例", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/test-cases")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "total" in data["data"]


def test_approve_test_case(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "审批用例", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    # get test cases
    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/test-cases")
    cases = resp.json()["data"]["items"]
    assert len(cases) > 0
    case_id = cases[0]["id"]

    resp = authorized_client.post(
        f"/testcases/test-cases/{case_id}/approve",
        data={"approval_status": "approved"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["approval_status"] == "approved"


def test_batch_approve(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "批量审批", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/test-cases")
    cases = resp.json()["data"]["items"]
    case_ids = [c["id"] for c in cases]

    resp = authorized_client.post(
        f"/testcases/outlines/{outline_id}/batch-approve",
        data={"case_ids": json.dumps(case_ids), "approval_status": "rejected"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["updated_count"] == len(case_ids)


def test_finish_review(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "完成评审", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.post(
        f"/testcases/outlines/{outline_id}/finish-review",
        data={"approval_status": "approved"},
    )
    assert resp.status_code == 200


def test_finish_review_completes_partial_outline_after_missing_scenes_are_filled(
    authorized_client,
    db_session,
):
    outline = TestCaseOutline(
        title="补齐遗漏测试点",
        status="partial_failed",
        total_scenes=2,
        processed_scenes=1,
        generated_count=1,
        error_message="部分场景未生成用例",
        scenes=[{"scene": "登录"}, {"scene": "退出"}],
    )
    db_session.add(outline)
    db_session.flush()
    db_session.add_all([
        TestCase(outline_id=outline.id, title="登录用例", scene_index=0),
        TestCase(outline_id=outline.id, title="退出用例", scene_index=1),
    ])
    db_session.commit()

    resp = authorized_client.post(
        f"/testcases/outlines/{outline.id}/finish-review",
        data={"approval_status": "approved"},
    )

    assert resp.status_code == 200
    db_session.refresh(outline)
    assert outline.status == "completed"
    assert outline.processed_scenes == 2
    assert outline.generated_count == 2
    assert outline.error_message is None


def test_finish_review_rejects_approval_when_a_scene_is_uncovered(
    authorized_client,
    db_session,
):
    outline = TestCaseOutline(
        title="遗漏测试点不能通过审批",
        status="partial_failed",
        total_scenes=2,
        scenes=[{"scene": "登录"}, {"scene": "退出"}],
    )
    db_session.add(outline)
    db_session.flush()
    db_session.add(TestCase(outline_id=outline.id, title="登录用例", scene_index=0))
    db_session.commit()

    response = authorized_client.post(
        f"/testcases/outlines/{outline.id}/finish-review",
        data={"approval_status": "approved"},
    )

    assert response.status_code == 409
    assert "未覆盖" in response.json()["detail"]
    db_session.refresh(outline)
    assert outline.approval_status != "approved"


def test_regenerate_outline(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "重新生成", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.post(f"/testcases/outlines/{outline_id}/regenerate")
    assert resp.status_code == 200
    assert resp.json()["code"] == 200


def test_preview_outline(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "预览大纲", "supplement": "场景1"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/preview")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "rows" in data["data"]


def test_match_test_case(authorized_client, mock_rag_service):
    _set_llm(mock_rag_service, scenes=[{"scene": "场景1"}, {"scene": "场景2"}])
    resp = authorized_client.post(
        "/testcases/outlines/create",
        data={"title": "匹配用例", "supplement": "场景1\n场景2"},
    )
    outline_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/testcases/outlines/{outline_id}/test-cases")
    cases = resp.json()["data"]["items"]
    assert len(cases) > 0
    case_id = cases[0]["id"]

    resp = authorized_client.post(
        f"/testcases/test-cases/{case_id}/match",
        data={"scene_index": 0},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["match_status"] == "matched"
