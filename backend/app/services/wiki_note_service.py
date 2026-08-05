import hashlib
import re
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from app.db.models import Document, DocumentChunk, WikiNote, WikiPage
from app.services.job_service import enqueue_job


def page_hash(page: WikiPage) -> str:
    return hashlib.sha256((page.content or "").encode("utf-8")).hexdigest()


def document_hash(document: Document) -> str:
    if document.preview_source_hash:
        return document.preview_source_hash
    chunk_hashes = "".join(chunk.content_hash for chunk in sorted(document.chunks, key=lambda item: item.ordinal))
    if chunk_hashes:
        return hashlib.sha256(chunk_hashes.encode("ascii")).hexdigest()
    updated = document.updated_at.isoformat() if document.updated_at else ""
    return hashlib.sha256(f"{document.id}:{document.file_size}:{updated}".encode("utf-8")).hexdigest()


def note_dict(note: WikiNote) -> dict:
    user = note.user
    return {
        "id": note.id,
        "page_id": note.page_id,
        "document_id": note.document_id,
        "user_id": note.user_id,
        "author": {
            "username": user.username if user else None,
            "full_name": user.full_name if user else None,
        },
        "note_type": note.note_type,
        "content": note.content,
        "visibility": note.visibility,
        "color": note.color,
        "tags": note.tags or [],
        "anchor": note.anchor,
        "page_content_hash": note.page_content_hash,
        "document_content_hash": note.document_content_hash,
        "anchor_status": note.anchor_status,
        "index_status": note.index_status,
        "index_error": note.index_error,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
    }


def create_note(db: Session, user_id: int, data) -> WikiNote:
    page = db.query(WikiPage).filter(WikiPage.id == data.page_id).first()
    if not page:
        raise LookupError("Wiki page not found")
    if data.note_type == "page":
        existing = db.query(WikiNote).filter(
            WikiNote.page_id == data.page_id,
            WikiNote.user_id == user_id,
            WikiNote.note_type == "page",
        ).first()
        if existing:
            raise FileExistsError("A page note already exists")
    note = WikiNote(
        user_id=user_id,
        page_content_hash=page_hash(page),
        anchor_status="attached",
        index_status="pending" if data.visibility == "public" else "not_indexed",
        **data.model_dump(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    _schedule_index(db, note)
    return note


def create_document_note(db: Session, document_id: int, user_id: int, data) -> WikiNote:
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise LookupError("Document not found")
    if data.note_type == "page":
        existing = db.query(WikiNote).filter(
            WikiNote.document_id == document_id,
            WikiNote.user_id == user_id,
            WikiNote.note_type == "page",
        ).first()
        if existing:
            raise FileExistsError("A document note already exists")
    note = WikiNote(
        document_id=document_id,
        user_id=user_id,
        document_content_hash=document_hash(document),
        anchor_status="attached",
        index_status="pending" if data.visibility == "public" else "not_indexed",
        **data.model_dump(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    _schedule_index(db, note)
    return note


def update_note(db: Session, note: WikiNote, data) -> WikiNote:
    was_public = note.visibility == "public"
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(note, key, value)
    if note.page_id:
        note.page_content_hash = page_hash(note.page)
    elif note.document_id:
        note.document_content_hash = document_hash(note.document)
    note.anchor_status = "attached"
    note.index_error = None
    note.index_status = "pending" if note.visibility == "public" else "not_indexed"
    db.commit()
    db.refresh(note)
    if note.visibility == "public":
        _schedule_index(db, note)
    elif was_public:
        _schedule_remove(db, note.id)
    return note


def delete_note(db: Session, note: WikiNote) -> None:
    note_id = note.id
    was_public = note.visibility == "public"
    db.delete(note)
    db.commit()
    if was_public:
        _schedule_remove(db, note_id)


def reconcile_anchor(note: WikiNote) -> None:
    if note.note_type == "page" or not note.anchor:
        note.anchor_status = "attached"
        return
    if note.page_id:
        current_hash = page_hash(note.page)
        stored_hash = note.page_content_hash
        content = note.page.content or ""
    else:
        current_hash = document_hash(note.document)
        stored_hash = note.document_content_hash
        content = "\n\n".join(
            item.content for item in sorted(note.document.chunks, key=lambda chunk: chunk.ordinal)
        )
    if stored_hash == current_hash:
        note.anchor_status = "attached"
        return
    quote = str(note.anchor.get("exact_quote") or "").strip()
    if quote and quote in content:
        note.anchor_status = "relocated"
        return
    if quote:
        candidates = [item.strip() for item in re.split(r"\n{2,}|(?<=[.!?。！？])", content) if item.strip()]
        best = max((SequenceMatcher(None, quote, item).ratio() for item in candidates), default=0)
        if best >= 0.78:
            note.anchor_status = "relocated"
            return
    note.anchor_status = "orphaned"


def execute_note_index_job(db: Session, note_id: int, *, remove: bool = False) -> None:
    from app.services.rag_service import rag_service

    vector_id = f"wiki_note_{note_id}"
    if remove:
        rag_service.vectorstore._collection.delete(ids=[vector_id])
        rag_service.vectorstore.persist()
        return
    note = db.query(WikiNote).filter(WikiNote.id == note_id).first()
    if not note or note.visibility != "public":
        rag_service.vectorstore._collection.delete(ids=[vector_id])
        rag_service.vectorstore.persist()
        return
    quote = (note.anchor or {}).get("exact_quote")
    target_title = note.page.title if note.page_id else note.document.original_name
    text = "\n\n".join(filter(None, [target_title, quote, note.content])).strip()
    metadata = {
        "source_type": "wiki_note" if note.page_id else "document_note",
        "note_id": note.id,
        "note_type": note.note_type,
        "visibility": "public",
    }
    if note.page_id:
        metadata["wiki_page_id"] = note.page_id
    else:
        metadata["document_id"] = note.document_id
    try:
        rag_service.vectorstore.add_texts(
            texts=[text],
            metadatas=[metadata],
            ids=[vector_id],
        )
        rag_service.vectorstore.persist()
        note.index_status = "completed"
        note.index_error = None
        db.commit()
    except Exception as exc:
        note.index_status = "failed"
        note.index_error = str(exc)[:1000]
        db.commit()
        raise


def _schedule_index(db: Session, note: WikiNote) -> None:
    enqueue_job(
        db,
        "wiki_note.index",
        {"note_id": note.id},
        created_by=note.user_id,
        dedupe_key=f"wiki_note.index:{note.id}",
        run_inline=False,
    )


def _schedule_remove(db: Session, note_id: int) -> None:
    enqueue_job(
        db,
        "wiki_note.remove",
        {"note_id": note_id},
        dedupe_key=f"wiki_note.remove:{note_id}",
        run_inline=False,
    )
