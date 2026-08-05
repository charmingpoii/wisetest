import io
from unittest.mock import Mock


def test_list_documents(authorized_client):
    resp = authorized_client.get("/documents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "items" in data["data"]


def test_upload_text_document(authorized_client, mock_rag_service):
    file = io.BytesIO(b"this is a test document content")
    resp = authorized_client.post(
        "/documents/upload",
        files={"file": ("test.md", file, "text/markdown")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert "data" in data
    mock_rag_service.process_and_index_document.assert_called()


def test_get_document(authorized_client):
    # upload first
    file = io.BytesIO(b"content")
    resp = authorized_client.post(
        "/documents/upload",
        files={"file": ("test.md", file, "text/markdown")},
    )
    doc_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/documents/{doc_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["id"] == doc_id


def test_reindex_stays_pending_until_worker_claims(authorized_client, monkeypatch):
    file = io.BytesIO(b"content")
    upload = authorized_client.post(
        "/documents/upload",
        files={"file": ("pending.md", file, "text/markdown")},
    )
    doc_id = upload.json()["data"]["id"]
    monkeypatch.setattr("app.api.documents.enqueue_job", Mock())

    response = authorized_client.post(f"/documents/{doc_id}/reindex")
    document = authorized_client.get(f"/documents/{doc_id}").json()["data"]

    assert response.status_code == 200
    assert document["status"] == "pending"


def test_delete_document(authorized_client, mock_rag_service):
    file = io.BytesIO(b"content")
    resp = authorized_client.post(
        "/documents/upload",
        files={"file": ("test.md", file, "text/markdown")},
    )
    doc_id = resp.json()["data"]["id"]

    resp = authorized_client.delete(f"/documents/{doc_id}")
    assert resp.status_code == 200
    mock_rag_service.delete_document_vectors.assert_called_with(doc_id)


def test_create_category(authorized_client):
    resp = authorized_client.post("/documents/categories", json={"name": "测试分类", "sort_order": 1})
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["name"] == "测试分类"


def test_list_categories(authorized_client):
    resp = authorized_client.get("/documents/categories/tree")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert isinstance(data["data"], list)


def test_update_category(authorized_client):
    resp = authorized_client.post("/documents/categories", json={"name": "旧分类"})
    cat_id = resp.json()["data"]["id"]

    resp = authorized_client.put(f"/documents/categories/{cat_id}", json={"name": "新分类"})
    assert resp.status_code == 200
    assert resp.json()["data"]["name"] == "新分类"


def test_delete_category(authorized_client):
    resp = authorized_client.post("/documents/categories", json={"name": "待删分类"})
    cat_id = resp.json()["data"]["id"]

    resp = authorized_client.delete(f"/documents/categories/{cat_id}")
    assert resp.status_code == 200
