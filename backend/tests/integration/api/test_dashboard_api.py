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
    assert "categories" in payload
    assert "wiki" in payload
    assert "outlines" in payload
    assert "quality" in payload
    assert "scene_coverage" in payload
    assert "trend" in payload
    assert "doc_distribution" in payload
    assert "recent_docs" in payload
    assert "recent_rules" in payload
    assert "skills" in payload
    assert "recent_skills" in payload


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
    assert "skills" in payload
    assert "recent_skills" in payload
    assert len(payload["trend"]) == 7
    assert "adopted" in payload["trend"][0]
    assert "testcases" in payload["trend"][0]
    # 不应包含 RAG 页签专属字段
    assert "documents" not in payload
    assert "chats" not in payload
    assert "doc_distribution" not in payload


def test_testcase_trend_counts_generated_cases_not_outlines(authorized_client, db_session):
    from datetime import datetime, time, timedelta

    from app.core.time import UTC, utc_now
    from app.db.models import TestCase, TestCaseOutline

    today = utc_now().date()
    yesterday = today - timedelta(days=1)
    before = authorized_client.get("/dashboard/stats/testcase").json()["data"]["trend"]
    before_by_date = {item["date"]: item for item in before}

    outline = TestCaseOutline(
        title="trend source outline",
        created_at=datetime.combine(yesterday, time.min, tzinfo=UTC),
    )
    db_session.add(outline)
    db_session.flush()
    db_session.add_all([
        TestCase(
            outline_id=outline.id,
            title="generated case one",
            created_at=datetime.combine(today, time.min, tzinfo=UTC),
        ),
        TestCase(
            outline_id=outline.id,
            title="generated case two",
            created_at=datetime.combine(today, time.min, tzinfo=UTC),
        ),
    ])
    db_session.commit()

    after = authorized_client.get("/dashboard/stats/testcase").json()["data"]["trend"]
    after_by_date = {item["date"]: item for item in after}

    assert after_by_date[str(today)]["testcases"] == before_by_date[str(today)]["testcases"] + 2
    assert after_by_date[str(yesterday)]["testcases"] == before_by_date[str(yesterday)]["testcases"]


def test_rag_stats_include_category_and_wiki_totals(authorized_client, db_session):
    from app.db.models import Category, WikiPage

    initial_category_total = db_session.query(Category).count()
    initial_wiki_total = db_session.query(WikiPage).count()
    db_session.add(Category(name="测试目录"))
    db_session.add(
        WikiPage(
            title="测试 Wiki",
            slug="test-wiki",
            type="source",
            path="/test-wiki",
        )
    )
    db_session.commit()

    resp = authorized_client.get("/dashboard/stats/rag")
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert payload["categories"]["total"] == initial_category_total + 1
    assert payload["wiki"]["total"] == initial_wiki_total + 1


def test_doc_distribution_uses_latest_document_and_aggregates_other(authorized_client, db_session):
    from datetime import datetime, timedelta

    from app.db.models import Category, Document

    base_time = datetime(2026, 1, 1)
    categories = [Category(name=f"目录 {index}") for index in range(9)]
    db_session.add_all(categories)
    db_session.flush()
    db_session.add_all([
        Document(
            filename=f"document-{index}.md",
            original_name=f"document-{index}.md",
            file_path=f"/tmp/document-{index}.md",
            file_type=".md",
            file_size=1,
            status="completed",
            category_id=category.id,
            created_at=base_time + timedelta(days=index),
        )
        for index, category in enumerate(categories)
    ])
    db_session.commit()

    resp = authorized_client.get("/dashboard/stats/rag")
    assert resp.status_code == 200
    distribution = resp.json()["data"]["doc_distribution"]

    assert [item["name"] for item in distribution[:8]] == [f"目录 {index}" for index in range(8, 0, -1)]
    assert distribution[-1] == {"name": "其他", "count": 1}


def test_doc_distribution_omits_other_with_eight_or_fewer_categories(authorized_client, db_session):
    from datetime import datetime

    from app.db.models import Category, Document

    category = Category(name="唯一目录")
    db_session.add(category)
    db_session.flush()
    db_session.add(
        Document(
            filename="only.md",
            original_name="only.md",
            file_path="/tmp/only.md",
            file_type=".md",
            file_size=1,
            status="completed",
            category_id=category.id,
            created_at=datetime(2026, 1, 1),
        )
    )
    db_session.commit()

    resp = authorized_client.get("/dashboard/stats/rag")
    assert resp.status_code == 200
    distribution = resp.json()["data"]["doc_distribution"]
    assert distribution == [{"name": "唯一目录", "count": 1}]
