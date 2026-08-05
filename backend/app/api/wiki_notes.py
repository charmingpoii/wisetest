from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import check_permission, get_user_permissions
from app.db.models import User, WikiNote
from app.db.session import get_db
from app.schemas.wiki_note import WikiNoteCreate, WikiNoteOut, WikiNoteRebind, WikiNoteUpdate
from app.services.wiki_note_service import (
    create_note,
    delete_note,
    note_dict,
    reconcile_anchor,
    update_note,
)


router = APIRouter(prefix="/wiki/notes", tags=["Wiki notes"])


def _enabled() -> None:
    if not settings.FEATURE_WIKI_NOTES:
        raise HTTPException(status_code=404, detail="Wiki notes are disabled")


def _can_manage(db: Session, user: User, note: WikiNote) -> bool:
    if note.user_id == user.id or user.is_superuser:
        return True
    return "wiki:note:manage" in {item.code for item in get_user_permissions(db, user.id)}


@router.post("")
def create_wiki_note(
    body: WikiNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:note:create")),
):
    _enabled()
    try:
        note = create_note(db, current_user.id, body)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"code": 200, "data": WikiNoteOut(**note_dict(note)).model_dump()}


@router.get("")
def list_wiki_notes(
    page_id: int,
    note_type: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("document:view")),
):
    _enabled()
    query = db.query(WikiNote).filter(
        WikiNote.page_id == page_id,
        or_(WikiNote.visibility == "public", WikiNote.user_id == current_user.id),
    )
    if note_type:
        query = query.filter(WikiNote.note_type == note_type)
    total = query.count()
    items = query.order_by(WikiNote.updated_at.desc()).offset(skip).limit(limit).all()
    changed = False
    for note in items:
        before = note.anchor_status
        reconcile_anchor(note)
        changed = changed or before != note.anchor_status
    if changed:
        db.commit()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [WikiNoteOut(**note_dict(note)).model_dump() for note in items],
        },
    }


@router.patch("/{note_id}")
def update_wiki_note(
    note_id: int,
    body: WikiNoteUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:note:create", "wiki:note:manage")),
):
    _enabled()
    note = db.query(WikiNote).filter(WikiNote.id == note_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Wiki note not found")
    if not _can_manage(db, current_user, note):
        raise HTTPException(status_code=403, detail="Cannot update another user's private note")
    note = update_note(db, note, body)
    return {"code": 200, "data": WikiNoteOut(**note_dict(note)).model_dump()}


@router.delete("/{note_id}")
def remove_wiki_note(
    note_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:note:create", "wiki:note:manage")),
):
    _enabled()
    note = db.query(WikiNote).filter(WikiNote.id == note_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Wiki note not found")
    if not _can_manage(db, current_user, note):
        raise HTTPException(status_code=403, detail="Cannot delete another user's private note")
    delete_note(db, note)
    return {"code": 200, "message": "Wiki note deleted"}


@router.post("/{note_id}/rebind")
def rebind_wiki_note(
    note_id: int,
    body: WikiNoteRebind,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_permission("wiki:note:create", "wiki:note:manage")),
):
    _enabled()
    note = db.query(WikiNote).filter(WikiNote.id == note_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Wiki note not found")
    if not _can_manage(db, current_user, note):
        raise HTTPException(status_code=403, detail="Cannot rebind another user's note")
    note = update_note(db, note, WikiNoteUpdate(anchor=body.anchor))
    return {"code": 200, "data": WikiNoteOut(**note_dict(note)).model_dump()}
