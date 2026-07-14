def test_dashboard_stats(authorized_client):
    """旧版聚合接口仍返回全部关键字段。"""
    resp = authorized_client.get("/dashboard/stats")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["code"] == 200
    payload = data["data"]
    assert "documents" in payload
    assert "users" in payload
    assert "chats" in payload
    assert "outlines" in payload
    assert "quality" in payload
    assert "scene_coverage" in payload
    assert "trend" in payload
    assert "doc_distribution" in payload
    assert "recent_docs" in payload
    assert "recent_rules" in payload


def test_dashboard_stats_rag(authorized_client):
    """RAG 页签接口仅返回知识库相关指标。"""
    resp = authorized_client.get("/dashboard/stats/rag")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["code"] == 200
    payload = data["data"]
    assert "documents" in payload
    assert "chats" in payload
    assert "doc_distribution" in payload
    assert "recent_docs" in payload
    assert "users" in payload
    # 不应包含测试页签专属字段
    assert "quality" not in payload
    assert "scene_coverage" not in payload
    assert "trend" not in payload


def test_dashboard_stats_testcase(authorized_client):
    """测试页签接口仅返回测试用例相关指标。"""
    resp = authorized_client.get("/dashboard/stats/testcase")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["code"] == 200
    payload = data["data"]
    assert "outlines" in payload
    assert "quality" in payload
    assert "scene_coverage" in payload
    assert "trend" in payload
    assert "recent_rules" in payload
    assert len(payload["trend"]) == 7
    assert "adopted" in payload["trend"][0]
    assert "testcases" in payload["trend"][0]
    # 不应包含 RAG 页签专属字段
    assert "documents" not in payload
    assert "chats" not in payload
    assert "doc_distribution" not in payload


def test_doc_distribution_sorted_desc(authorized_client):
    """文档分布应按 count 降序排列。"""
    resp = authorized_client.get("/dashboard/stats/rag")
    assert resp.status_code == 200
    distribution = resp.json()["data"]["doc_distribution"]
    counts = [item["count"] for item in distribution]
    assert counts == sorted(counts, reverse=True)
