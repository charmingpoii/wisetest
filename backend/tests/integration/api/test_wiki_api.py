def test_get_document_wiki(authorized_client):
    """Wiki 接口应返回文档 Wiki 状态与内容字段。"""
    # 假设 init_data 已经创建了 id=1 的文档或需要手动创建
    # 这里先简单验证接口存在且对不存在的文档返回 404
    resp = authorized_client.get("/documents/99999/wiki")
    assert resp.status_code == 404


def test_convert_document_wiki_not_found(authorized_client):
    """对不存在的文档触发 Wiki 转换应返回 404。"""
    resp = authorized_client.post("/documents/99999/wiki/convert")
    assert resp.status_code == 404


def test_wiki_pages_list(authorized_client):
    """Wiki 页面列表接口应返回 200。"""
    resp = authorized_client.get("/wiki/pages")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "total" in data["data"]
    assert "items" in data["data"]


def test_wiki_page_detail_not_found(authorized_client):
    """访问不存在的 Wiki 页面应返回 404。"""
    resp = authorized_client.get("/wiki/pages/not-exist-slug")
    assert resp.status_code == 404


def test_wiki_health(authorized_client):
    """Wiki 健康检查接口应返回 4 个维度的报告。"""
    resp = authorized_client.get("/wiki/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    report = data["data"]
    assert "consistency" in report
    assert "completeness" in report
    assert "islands" in report
    assert "cross_directory" in report


def test_wiki_graph(authorized_client):
    """Wiki 链接图接口应返回节点和边。"""
    resp = authorized_client.get("/wiki/graph")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "nodes" in data["data"]
    assert "edges" in data["data"]
