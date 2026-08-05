from pathlib import Path

from app.core.config import settings
from app.db.models import BackgroundJob, Document, DocumentChunk, User, WikiNote, WikiPage


def _document(db_session, *, name="preview.txt"):
    upload_root = Path(settings.UPLOAD_DIR)
    upload_root.mkdir(parents=True, exist_ok=True)
    path = upload_root / name
    path.write_bytes(b"first chunk\nsecond chunk")
    document = Document(
        filename=name,
        original_name=name,
        file_path=str(path),
        file_type=".txt",
        mime_type="text/plain",
        file_size=path.stat().st_size,
        storage_backend="local",
        storage_key=name,
        status="completed",
        parse_status="completed",
        index_status="completed",
    )
    db_session.add(document)
    db_session.commit()
    db_session.refresh(document)
    return document


def test_preview_session_is_required_and_bound_to_document(authorized_client, db_session):
    document = _document(db_session)

    session_response = authorized_client.post(f"/documents/{document.id}/preview-session")
    assert session_response.status_code == 200
    token = session_response.json()["data"]["token"]

    response = authorized_client.get(
        f"/documents/{document.id}/preview/file",
        params={"token": token},
    )
    assert response.status_code == 200
    assert response.content == b"first chunk\nsecond chunk"

    tampered = authorized_client.get(
        f"/documents/{document.id}/preview/file",
        params={"token": token + "tampered"},
    )
    assert tampered.status_code == 403


def test_preview_artifact_requires_a_separate_purpose_token(authorized_client, db_session):
    document = _document(db_session, name="office.docx")
    artifact_key = f"previews/{document.id}/cached.pdf"
    artifact_path = Path(settings.UPLOAD_DIR) / artifact_key
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_bytes(b"%PDF-cached-preview")
    document.preview_status = "completed"
    document.preview_storage_backend = "local"
    document.preview_storage_key = artifact_key
    document.preview_mime_type = "application/pdf"
    db_session.commit()

    source_session = authorized_client.post(f"/documents/{document.id}/preview-session").json()["data"]
    wrong_purpose = authorized_client.get(
        f"/documents/{document.id}/preview/artifact",
        params={"token": source_session["token"]},
    )
    assert wrong_purpose.status_code == 403

    artifact_session = authorized_client.post(f"/documents/{document.id}/preview/artifact-session")
    assert artifact_session.status_code == 200
    artifact = authorized_client.get(
        f"/documents/{document.id}/preview/artifact",
        params={"token": artifact_session.json()["data"]["token"]},
    )
    assert artifact.status_code == 200
    assert artifact.content == b"%PDF-cached-preview"


def test_chunk_list_filters_and_context_increments_hit_count(authorized_client, db_session):
    document = _document(db_session, name="chunks.txt")
    chunks = [
        DocumentChunk(
            chunk_key=f"{document.id}_{index}",
            document_id=document.id,
            ordinal=index,
            page_number=index + 1,
            content=content,
            content_hash=str(index) * 64,
        )
        for index, content in enumerate(["alpha requirement", "beta behavior", "gamma result"])
    ]
    db_session.add_all(chunks)
    db_session.commit()

    response = authorized_client.get(f"/documents/{document.id}/chunks", params={"q": "beta"})
    assert response.status_code == 200
    assert response.json()["data"]["total"] == 1

    context = authorized_client.get(f"/documents/{document.id}/chunks/{document.id}_1/context")
    assert context.status_code == 200
    payload = context.json()["data"]
    assert payload["previous"]["chunk_key"] == f"{document.id}_0"
    assert payload["current"]["chunk_key"] == f"{document.id}_1"
    assert payload["next"]["chunk_key"] == f"{document.id}_2"
    db_session.refresh(chunks[1])
    assert chunks[1].hit_count == 1


def test_evaluation_duplicate_revoke_and_reactivate(authorized_client, db_session):
    document = _document(db_session, name="feedback.txt")
    body = {
        "target_type": "document",
        "target_key": str(document.id),
        "rating": 2,
        "vote": -1,
        "tags": ["outdated"],
        "comment": "Needs a refresh",
    }
    created = authorized_client.post("/feedback/evaluations", json=body)
    assert created.status_code == 200
    evaluation_id = created.json()["data"]["id"]
    assert created.json()["data"]["context_snapshot"]["document_id"] == document.id

    duplicate = authorized_client.post("/feedback/evaluations", json=body)
    assert duplicate.status_code == 409

    summary = authorized_client.get(
        "/feedback/evaluations/summary",
        params={"target_type": "document", "target_key": document.id},
    ).json()["data"]
    assert summary["down_count"] == 1
    assert summary["average_rating"] == 2.0

    revoked = authorized_client.delete(f"/feedback/evaluations/{evaluation_id}")
    assert revoked.status_code == 200
    reactivated = authorized_client.post(
        "/feedback/evaluations",
        json={**body, "rating": 4, "vote": 1},
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["data"]["id"] == evaluation_id
    assert reactivated.json()["data"]["is_active"] is True


def test_wiki_page_note_is_unique_and_public_note_is_queued(authorized_client, db_session):
    page = WikiPage(
        title="Notes",
        slug="notes",
        type="concept",
        path="concepts/notes.md",
        content="# Notes\n\nStable paragraph for annotation.",
    )
    db_session.add(page)
    db_session.commit()
    db_session.refresh(page)

    page_note = authorized_client.post(
        "/wiki/notes",
        json={"page_id": page.id, "note_type": "page", "content": "My note"},
    )
    assert page_note.status_code == 200
    assert authorized_client.post(
        "/wiki/notes",
        json={"page_id": page.id, "note_type": "page", "content": "Duplicate"},
    ).status_code == 409

    public_note = authorized_client.post(
        "/wiki/notes",
        json={
            "page_id": page.id,
            "note_type": "comment",
            "content": "Useful context",
            "visibility": "public",
            "anchor": {"block_id": "wiki-block-1", "exact_quote": "Stable paragraph"},
        },
    )
    assert public_note.status_code == 200
    note_id = public_note.json()["data"]["id"]
    job = db_session.query(BackgroundJob).filter(
        BackgroundJob.task_type == "wiki_note.index",
        BackgroundJob.payload["note_id"].as_integer() == note_id,
    ).first()
    assert job is not None
    assert job.status == "pending"

    rebound = authorized_client.post(
        f"/wiki/notes/{note_id}/rebind",
        json={"anchor": {"block_id": "wiki-block-2", "exact_quote": "annotation"}},
    )
    assert rebound.status_code == 200
    assert rebound.json()["data"]["anchor_status"] == "attached"


def test_document_notes_bind_to_source_document_and_keep_page_notes_compatible(authorized_client, db_session):
    document = _document(db_session, name="source-notes.txt")
    db_session.add(DocumentChunk(
        chunk_key=f"{document.id}_0",
        document_id=document.id,
        ordinal=0,
        content="Original requirement text for annotation.",
        content_hash="a" * 64,
    ))
    db_session.commit()

    page_note = authorized_client.post(
        f"/documents/{document.id}/notes",
        json={"note_type": "page", "content": "Source document note"},
    )
    assert page_note.status_code == 200
    assert page_note.json()["data"]["document_id"] == document.id
    assert page_note.json()["data"]["page_id"] is None
    assert authorized_client.post(
        f"/documents/{document.id}/notes",
        json={"note_type": "page", "content": "Duplicate"},
    ).status_code == 409

    public_comment = authorized_client.post(
        f"/documents/{document.id}/notes",
        json={
            "note_type": "comment",
            "content": "Review this requirement",
            "visibility": "public",
            "anchor": {"chunk_key": f"{document.id}_0", "exact_quote": "requirement text"},
        },
    )
    assert public_comment.status_code == 200
    note_id = public_comment.json()["data"]["id"]
    assert db_session.query(BackgroundJob).filter(
        BackgroundJob.task_type == "wiki_note.index",
        BackgroundJob.payload["note_id"].as_integer() == note_id,
    ).first() is not None

    listed = authorized_client.get(f"/documents/{document.id}/notes")
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 2


def test_docx_preview_uses_source_file_renderer(authorized_client, db_session):
    document = _document(db_session, name="styled.docx")
    document.file_type = ".docx"
    document.mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    db_session.commit()
    response = authorized_client.get(f"/documents/{document.id}/preview")
    assert response.status_code == 200
    assert response.json()["data"]["preview_type"] == "docx"
